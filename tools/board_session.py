"""A board belongs to one session at a time.

A held port only says who has the tty open NOW: a pass closes it between its
flash, its boot and its suite, and a suite between its fixtures and a
`tools/board.py` call, so a second worker's command once landed in those gaps
and the two sessions interleaved on one T-Deck (2026-11-28). A session -- a
pass, a suite run, or one `tools/board.py` verb -- therefore holds its board
for its whole life: an flock on `~/.cache/moybyte/board-<board>.lock`, whose file names the
holder. Any other session that asks is refused, naming that holder, the way
a held port is.

The processes a session starts are inside it: `take` puts a token in the
environment (`MOYBYTE_BOARD_SESSIONS`, `board=token,...`), and a holder whose
token is in ours is our own session. The lock dies with the process that
took it, so there is nothing stale to clear.

    with board_session.take("tdeck", "tools/board.py pass tdeck"):
        ...                      # BoardSessionHeld if another session has it
    board_session.refuse_if_other("tdeck")   # a check that takes nothing
"""

import contextlib
import fcntl
import json
import os
import secrets
import sys
import time

ENV = "MOYBYTE_BOARD_SESSIONS"
DIR_ENV = "MOYBYTE_SESSION_DIR"
USED = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                    ".build", "board_used")


class BoardSessionHeld(RuntimeError):
    def __init__(self, board, holder):
        self.board, self.holder = board, holder
        super().__init__(
            "%s belongs to another session: %s -- wait for it to end (it "
            "frees the board when its process exits)" % (board, describe(holder)))


def lock_dir():
    return os.environ.get(DIR_ENV) or os.path.join(
        os.path.expanduser("~"), ".cache", "moybyte")


def _path(board):
    return os.path.join(lock_dir(), "board-%s.lock" % board)


def _ours():
    """{board: token} of the sessions this process is inside."""
    out = {}
    for item in os.environ.get(ENV, "").split(","):
        board, _, token = item.partition("=")
        if board and token:
            out[board] = token
    return out


def describe(holder):
    if not holder:
        return "a session that is starting"
    return "pid %s, %s, in %s, since %s" % (
        holder.get("pid", "?"), holder.get("what", "?")[:120],
        holder.get("cwd", "?"),
        time.strftime("%H:%M:%S", time.localtime(holder.get("since", 0))))


def _read(fh):
    fh.seek(0)
    try:
        return json.loads(fh.read() or "null")
    except ValueError:
        return None


def holder(board):
    """The record of the session holding `board`, None when it is free. A
    session this process is inside is reported as free."""
    path = _path(board)
    if not os.path.exists(path):
        return None
    with open(path, "r") as fh:
        try:
            fcntl.flock(fh, fcntl.LOCK_SH | fcntl.LOCK_NB)
        except BlockingIOError:
            got = _read(fh)
            if got and got.get("token") == _ours().get(board):
                return None
            return got or {}
        fcntl.flock(fh, fcntl.LOCK_UN)
    return None


def refuse_if_other(board):
    """Raise BoardSessionHeld when another session holds `board`."""
    got = holder(board)
    if got is not None:
        raise BoardSessionHeld(board, got)


def _lock(fh, tries=20):
    """None once `fh` holds the lock; else the holder's record. A record
    with no token is a holder writing it, or `holder`'s brief shared probe,
    so that is asked again for a second before it counts."""
    for _ in range(tries):
        try:
            fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return None
        except BlockingIOError:
            got = _read(fh) or {}
            if got.get("token"):
                return got
            time.sleep(0.05)
    return got


@contextlib.contextmanager
def take(board, what=None):
    """Hold `board` for the block. Inside a session that already holds it
    (this process's, or the one that started it), the block runs as its part.
    USED is touched: `tools/worktree.py prune` keeps a tree that drove a board
    in the last hours."""
    with contextlib.suppress(OSError):
        os.makedirs(os.path.dirname(USED), exist_ok=True)
        with open(USED, "a"):
            os.utime(USED)
    os.makedirs(lock_dir(), exist_ok=True)
    fh = open(_path(board), "a+")
    try:
        got = _lock(fh)
        if got is not None:
            if got.get("token") and got.get("token") == _ours().get(board):
                yield
                return
            raise BoardSessionHeld(board, got)
        token = secrets.token_hex(8)
        fh.seek(0)
        fh.truncate()
        fh.write(json.dumps({
            "pid": os.getpid(), "token": token, "since": time.time(),
            "cwd": os.getcwd(), "what": what or " ".join(sys.argv) or "?"}))
        fh.flush()
        before = os.environ.get(ENV)
        mine = dict(_ours(), **{board: token})
        os.environ[ENV] = ",".join("%s=%s" % kv for kv in sorted(mine.items()))
        try:
            yield
        finally:
            if before is None:
                os.environ.pop(ENV, None)
            else:
                os.environ[ENV] = before
            fh.seek(0)
            fh.truncate()
            fh.flush()
    finally:
        fh.close()
