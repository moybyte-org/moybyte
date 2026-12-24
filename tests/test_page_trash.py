"""The Trash of a page whose files are kept elsewhere (web_runner/trash_link.py
over StoreWatcher): what the page's own files layer did to its Trash is done
again in the store of record, here a board's, by the C a board runs
(native/moy_net/moy_sync_apply.c, native/moy_store/moy_ufiles.c), and in the
browser's own storage by tests/test_web_files.py's page.
"""

import json
import os
import sys

import pytest

import runtime  # noqa: F401  -- registers the flat names
from runtime import moy_ufiles as uf
from runtime.moy_sync import FILES_ROOT_ID, apply_ops
from runtime.moy_sync_watch import StoreWatcher

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "firmware", "web_runner"))
import trash_link  # noqa: E402

BIN = bytes(range(256)) * 8


def _tree(top):
    return {p.relative_to(top).as_posix(): p.read_bytes() for p in top.rglob("*")
            if p.is_file() and ".moybak" not in p.name}


class Page:
    """A page's files and a board's, each with its own files layer."""

    def __init__(self, tmp_path, files=(), on_board=(), names=(), theirs=()):
        self.carts, self.bcarts = tmp_path / "page/carts", tmp_path / "board/carts"
        self.here, self.board = tmp_path / "page/files", tmp_path / "board/files"
        for top in (self.carts, self.bcarts, self.here, self.board):
            top.mkdir(parents=True)
        for rel, data in dict(files).items():
            for top in (self.here, self.board):
                self.write(top, rel, data)
        for rel, data in dict(on_board).items():
            self.write(self.board, rel, data)
        self.w = StoreWatcher(str(self.here), root_id=FILES_ROOT_ID, theirs=theirs)
        self.bin = None if names == "older" else \
            trash_link.Trash(self.w, str(self.carts), None if names is None else self.names())
        self.ops = []

    def write(self, top, rel, data):
        (top / rel).parent.mkdir(parents=True, exist_ok=True)
        (top / rel).write_bytes(data)

    def names(self):
        """GET /trash.json's (tests/test_moy_webhost.py)."""
        return [(".Trash/%s/%s" % (k, os.path.basename(uf.trash_path(k, n, str(self.bcarts))))
                 + ("/" if uf.kinds()[k][1] else ""))
                for k, n in uf.trash_list(str(self.bcarts))]

    def delete(self, kind, name):
        return uf.delete_file(kind, name, str(self.carts))

    def restore(self, kind, name):
        return uf.restore_file(kind, name, str(self.carts))

    def console(self, verb, *args):
        """A verb of the board's own Files: no news in the page's log."""
        if self.bin:
            self.bin.follow()
        out = verb(*args, str(self.bcarts))
        uf.trash_log()
        return out

    def trash(self, board=False):
        return sorted(uf.trash_list(str(self.bcarts if board else self.carts)))

    def push(self, refuse=None, turns=6):
        """The page's sweeps, each op applied on the board; `refuse` answers
        an op with a reason instead."""
        for _ in range(turns):
            if self.bin:
                self.bin.follow()
            self.w.sweep()
            ops = self.w.take()
            if ops:
                err, n = [], 0
                for i, op in enumerate(ops):
                    self.ops.append(op)
                    why = refuse(op) if refuse else None
                    bad = [[0, why]] if why else apply_ops(str(self.board), [op], FILES_ROOT_ID)[1]
                    n += not bad
                    err += [[i, e[1]] for e in bad]
                self.w.ack(True, json.dumps({"ok": n, "err": err}))
            while self.bin and self.bin.wants:     # GET /files.json?f=
                p = self.bin.wants.pop(0)
                for rel, data in _tree(self.board).items():
                    if rel == p or rel.startswith(p + "/"):
                        self.write(self.here, rel, data)
                self.w.adopt(p)

    def sent(self):
        """The bytes of files the ops carried."""
        return sum(len(op.get("t", op.get("b", ""))) for op in self.ops)

    def live(self, board=False):
        return {rel: d for rel, d in _tree(self.board if board else self.here).items()
                if not rel.startswith(".")}


FILES = {"Pictures/sun.moyimg": b"sun", "Documents/todo.txt": b"list", "Documents/a.md": b"a",
         "Roms/game.gb": b"rom", "Recordings/one/take.json": b"{}",
         "Recordings/one/part0.pcm": BIN}


def test_a_delete_goes_into_the_board_s_trash_and_back_by_name_alone(tmp_path):
    p = Page(tmp_path, FILES)
    uf.history_commit("drawings", "sun", [1], root=str(p.bcarts))
    for kind, name in (("drawings", "sun"), ("docs", "todo.txt"), ("roms", "game.gb"),
                       ("recordings", "one")):
        p.delete(kind, name)
    p.push()
    assert p.live(True) == p.live() == {"Documents/a.md": b"a"}
    assert p.trash(True) == p.trash() == sorted([
        ("drawings", "sun"), ("docs", "todo.txt"), ("roms", "game.gb"), ("recordings", "one")])
    # The board's own Files brings one back, its undo history with it.
    assert p.console(uf.restore_file, "drawings", "sun") == "sun"
    assert uf.history_ops("drawings", "sun", str(p.bcarts)) == [1]
    p.console(uf.delete_file, "drawings", "sun")
    for kind, name in (("drawings", "sun"), ("docs", "todo.txt"), ("roms", "game.gb"),
                       ("recordings", "one")):
        p.restore(kind, name)
    p.push()
    assert p.live(True) == p.live() == FILES
    assert p.trash(True) == p.trash() == []
    assert p.sent() == 0


def test_a_delete_and_its_undo_between_two_sweeps(tmp_path):
    p = Page(tmp_path, FILES)
    p.delete("docs", "a")
    p.restore("docs", "a")
    p.delete("roms", "game.gb")
    p.push()
    assert p.live(True) == p.live() == {k: v for k, v in FILES.items() if k != "Roms/game.gb"}
    assert p.trash(True) == [("roms", "game.gb")] and p.sent() == 0


def test_emptying_the_page_s_trash_takes_what_it_showed_and_nothing_else(tmp_path):
    p = Page(tmp_path, FILES, on_board={"Music/old.moysong": b"tune", "Documents/b.md": b"b"})
    p.console(uf.delete_file, "music", "old")
    p.bin.listed(p.names())
    p.delete("docs", "a")
    p.delete("recordings", "one")
    p.push()
    p.console(uf.delete_file, "docs", "b")      # on the console, unseen here
    assert ("music", "old") in p.trash()
    uf.empty_trash(str(p.carts))
    p.push()
    assert p.trash() == [] and p.trash(True) == [("docs", "b")]


def test_what_the_console_deleted_is_restored_from_the_page(tmp_path):
    """The page has a name for it and none of its bytes: the board moves the
    file, and the page pulls that one."""
    p = Page(tmp_path, FILES, on_board={"Music/old.moysong": b"tune",
                                        "Documents/Stories/pond/story.json": b"{}"})
    p.console(uf.delete_file, "music", "old")
    p.console(uf.delete_file, "stories", "pond")
    p.bin.listed(p.names())
    assert p.trash() == p.trash(True) == [("music", "old"), ("stories", "pond")]
    p.push()
    p.restore("music", "old")
    p.restore("stories", "pond")
    p.bin.follow()                          # the frame's: no stand-in is a file
    assert "Music/old.moysong" not in p.live()
    p.push()
    assert p.live(True) == p.live()
    assert p.live()["Music/old.moysong"] == b"tune"
    assert p.live()["Documents/Stories/pond/story.json"] == b"{}"
    assert p.trash() == p.trash(True) == [] and p.sent() == 0
    # Pulled again, the lists stay one.
    p.delete("music", "old")
    p.push()
    p.bin.listed(p.names())
    assert p.trash() == p.trash(True) == [("music", "old")]
    p.console(uf.empty_trash)
    p.bin.listed(p.names())
    assert p.trash() == []


def test_names_the_board_has_taken(tmp_path):
    """The board's Trash and its folders hold what the page never saw: each
    file keeps its own bytes and nothing is written over."""
    p = Page(tmp_path, FILES)
    p.write(p.bcarts.parent / "files", ".Trash/roms/game.gb", b"another")
    p.delete("roms", "game.gb")
    p.push()
    assert _tree(p.board)[".Trash/roms/game.gb"] == b"another"
    assert _tree(p.board)[".Trash/roms/game_2.gb"] == b"rom"
    assert p.trash() == [("roms", "game.gb")]
    p.bin.listed(p.names())                 # both, the page's own still by its name
    assert p.trash() == [("roms", "game.gb"), ("roms", "game_2.gb")]
    p.write(p.board, "Roms/game.gb", b"third")
    assert p.restore("roms", "game.gb") == "game.gb"
    p.push()
    assert p.live(True)["Roms/game.gb"] == b"third"
    assert p.live(True)["Roms/game_2.gb"] == p.live()["Roms/game_2.gb"] == b"rom"
    assert "Roms/game.gb" not in p.live()
    assert p.trash(True) == [("roms", "game.gb")] and p.trash() == [("roms", "game_2.gb")]
    p.restore("roms", "game_2.gb")          # the console's other, known by name alone
    p.push()
    assert b"another" in p.live().values() and p.trash(True) == []


def test_what_was_not_sent_yet_is_there_before_it_is_moved(tmp_path):
    p = Page(tmp_path, FILES)
    p.write(p.here, "Documents/a.md", b"a, edited")
    p.delete("docs", "a")
    p.write(p.here, "Documents/new.md", b"new")
    p.delete("docs", "new")
    # A rename and a delete of it between two sweeps: the board's old name goes.
    uf.rename_file("docs", "todo.txt", "done.txt", str(p.carts))
    p.delete("docs", "done.txt")
    p.push()
    assert _tree(p.board)[".Trash/docs/a.md"] == b"a, edited"
    assert p.trash(True) == p.trash() == [("docs", "a"), ("docs", "done.txt"), ("docs", "new")]
    assert not [rel for rel in p.live(True) if rel.startswith("Documents")]


def test_a_new_file_of_the_name_waits_for_the_old_one_to_go(tmp_path):
    p = Page(tmp_path, FILES)
    p.write(p.here, "Documents/a.md", b"edited")
    p.delete("docs", "a")
    p.write(p.here, "Documents/a.md", b"another")
    p.push()
    assert _tree(p.board)[".Trash/docs/a.md"] == b"edited"
    assert p.live(True)["Documents/a.md"] == b"another"


def test_what_cannot_go_into_the_trash_is_put_back_and_asked_about(tmp_path):
    p = Page(tmp_path, FILES)
    p.delete("roms", "game.gb")
    p.delete("recordings", "one")
    p.push(refuse=lambda op: "OSError: [Errno 28]" if "trash" in op else None)
    assert p.live() == p.live(True) == FILES and p.trash() == []
    assert p.bin.asks == ["Roms/game.gb", "Recordings/one"]
    p.bin.asks.clear()
    trash_link.remove(str(p.here / "Roms/game.gb"))         # "Delete"
    trash_link.remove(str(p.here / "Recordings/one"))
    p.push()
    assert set(p.live(True)) == {"Pictures/sun.moyimg", "Documents/todo.txt", "Documents/a.md"}
    assert p.trash(True) == []


def test_a_file_open_on_the_board_stays_and_is_not_asked_about(tmp_path):
    p = Page(tmp_path, FILES)
    p.delete("docs", "a")
    p.push(refuse=lambda op: "open on the board")
    assert p.live() == p.live(True) == FILES and p.bin.asks == []


def test_a_restore_the_board_cannot_make(tmp_path):
    p = Page(tmp_path, FILES, on_board={"Music/old.moysong": b"tune"})
    p.console(uf.delete_file, "music", "old")
    p.bin.listed(p.names())
    p.delete("docs", "a")
    p.push()
    p.console(uf.empty_trash)           # on the console meanwhile
    p.restore("music", "old")
    p.restore("docs", "a")
    p.push()
    assert p.bin.lost == ["old.moysong"] and p.bin.relist
    assert p.live() == p.live(True) == FILES    # what the page had, it wrote again


def test_a_board_with_no_trash_is_asked_about_first(tmp_path):
    p = Page(tmp_path, FILES, names=None)
    p.delete("roms", "game.gb")
    p.push()
    assert p.live() == p.live(True) == FILES and p.ops == []
    assert p.bin.asks == ["Roms/game.gb"]


def test_an_older_board_takes_the_delete_as_it_always_did(tmp_path):
    """It answers GET /trash.json 404, so no op it cannot read is sent. Nor
    would one leave it between: a delete that names the Trash is a delete."""
    p = Page(tmp_path, FILES, names="older")
    p.delete("roms", "game.gb")
    p.push()
    assert "Roms/game.gb" not in p.live(True) and p.trash(True) == []
    assert p.ops == [{"p": "Roms/game.gb", "d": 1}]
    known = {"p", "t", "b", "part", "pub", "d", "dc"}       # what firmware before it reads
    p = Page(tmp_path / "new", FILES)
    p.delete("roms", "game.gb")
    p.push()
    (op,) = p.ops
    assert {k: v for k, v in op.items() if k in known} == {"p": "Roms/game.gb", "d": 1}


def test_an_older_page_deletes_for_good(tmp_path):
    p = Page(tmp_path, FILES)
    assert apply_ops(str(p.board), [{"p": "Roms/game.gb", "d": 1}], FILES_ROOT_ID)[0] == 1
    assert "Roms/game.gb" not in p.live(True) and p.trash(True) == []


@pytest.mark.parametrize("op, why", [
    ({"p": "Roms/game.gb", "d": 1, "trash": ".Trash/docs/game.gb"}, "not a Trash path"),
    ({"p": "Roms/game.gb", "d": 1, "trash": "Roms/other.gb"}, "not a Trash path"),
    ({"p": "Roms/game.gb", "d": 1, "trash": ".Trash/roms/../../x"}, "not a Trash path"),
    ({"p": "Roms/game.gb", "d": 1, "trash": 5}, "not a Trash path"),
    ({"p": "Roms/none.gb", "d": 1, "trash": ".Trash/roms/none.gb"}, "not there"),
    ({"p": "Roms/x.gb", "restore": ".Trash/roms/none.gb"}, "not there"),
    ({"p": ".Trash/roms", "d": 1}, "not a file kind"),
    ({"p": ".Trash/roms/game.gb", "t": "x"}, "not a file kind"),
    ({"p": ".Trash/other/x", "d": 1}, "not a Trash path"),
])
def test_an_op_that_names_no_item_moves_nothing(tmp_path, op, why):
    p = Page(tmp_path, FILES)
    n, err, _ = apply_ops(str(p.board), [op], FILES_ROOT_ID)
    assert n == 0 and err == [(0, why)]
    assert p.live(True) == FILES and p.trash(True) == []


# -- the browser's own storage ------------------------------------------------------

class Site:
    """A page that keeps its own files, and its storage: {path: bytes}, which
    has only a move, a write and a removal (moy_store.mjs)."""

    def __init__(self, tmp_path, files, full=()):
        self.carts, self.here = tmp_path / "carts", tmp_path / "files"
        self.carts.mkdir()
        for rel, data in files.items():
            (self.here / rel).parent.mkdir(parents=True, exist_ok=True)
            (self.here / rel).write_bytes(data)
        self.w = StoreWatcher(str(self.here), root_id=FILES_ROOT_ID, keeps=True)
        self.bin = trash_link.Trash(self.w, str(self.carts), True)
        self.store = dict(files)
        self.full = set(full)               # what fails to be written or moved
        self.wrote = []

    def _op(self, op):
        p, there = op["p"], self.store
        a, b = (p, op.get("trash")) if "trash" in op else (op.get("restore"), p)
        if a and b:
            if b in self.full:
                return "QuotaExceededError"
            if a not in there:
                return "not there"
            there[b] = there.pop(a)
        elif "dc" in op:
            for rel in [rel for rel in there if rel.startswith(p + "/")]:
                del there[rel]
        elif "d" in op:
            there.pop(p, None)
        else:
            self.wrote.append(p)
            there[p] = op["t"].encode()
        return None

    def push(self, turns=6):
        for _ in range(turns):
            self.bin.follow()
            self.w.sweep()
            ops = self.w.take()
            for rel in self.w.take_kept():          # keptPump, before the batch lands
                at = self.here / rel
                if at.exists():
                    ok = rel not in self.full
                    if ok:
                        self.wrote.append(rel)
                        self.store[rel] = at.read_bytes()
                    self.w.landed(rel, ok)
            if ops:
                err = [[i, why] for i, why in enumerate([self._op(op) for op in ops]) if why]
                self.w.ack(True, json.dumps({"ok": len(ops) - len(err), "err": err}))

    def same(self):
        """The storage holds what the VFS shows, its Trash too, whose order
        there is its files' times."""
        return self.store == {rel: d for rel, d in _tree(self.here).items()
                              if ".history" not in rel and rel != ".Trash/.order"}


ROM = b"\xff\xfe" + BIN                      # small, and no text a batch carries


def test_the_browser_s_own_trash_outlives_the_tab(tmp_path):
    s = Site(tmp_path, dict(FILES, **{"Roms/z.gb": ROM}))
    root = str(s.carts)
    for kind, name in (("docs", "a"), ("roms", "z.gb"), ("recordings", "one")):
        uf.delete_file(kind, name, root)
    s.push()
    assert s.same() and s.wrote == []       # moved, never written again
    assert s.store[".Trash/roms/z.gb"] == ROM and s.store[".Trash/docs/a.md"] == b"a"
    for kind, name in (("docs", "a"), ("roms", "z.gb"), ("recordings", "one")):
        uf.restore_file(kind, name, root)
    s.push()
    assert s.same() and s.wrote == []
    for kind, name in (("docs", "a"), ("recordings", "one")):
        uf.delete_file(kind, name, root)
    uf.empty_trash(root)
    s.push()
    assert s.same() and not [rel for rel in s.store if rel.startswith((".Trash", "Recordings"))]


def test_the_browser_s_trash_takes_what_was_not_kept_yet(tmp_path):
    s = Site(tmp_path, FILES)
    root = str(s.carts)
    (s.here / "Roms/new.gb").write_bytes(ROM)
    (s.here / "Documents/a.md").write_bytes(b"a, edited")
    uf.delete_file("roms", "new.gb", root)
    uf.delete_file("docs", "a", root)
    s.push()
    assert s.same() and s.store[".Trash/docs/a.md"] == b"a, edited"
    # ...and taken out again before it was, a new file.
    (s.here / "Roms/more.gb").write_bytes(ROM)
    uf.delete_file("roms", "more.gb", root)
    uf.restore_file("roms", "more.gb", root)
    s.push()
    assert s.same() and "Roms/more.gb" in s.store


def test_what_the_browser_cannot_move_is_put_back_whole_and_asked_about(tmp_path):
    s = Site(tmp_path, FILES, full=[".Trash/recordings/one/take.json", ".Trash/docs/a.md"])
    root = str(s.carts)
    uf.delete_file("recordings", "one", root)
    uf.delete_file("docs", "a", root)
    s.push()
    assert s.bin.asks == ["Recordings/one", "Documents/a.md"]
    assert s.store == FILES and s.same()
    s.full.clear()
    uf.delete_file("docs", "a", root)
    s.push()
    assert s.same() and ".Trash/docs/a.md" in s.store
