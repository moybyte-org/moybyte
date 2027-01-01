"""A test file whose every test starts from a process that has run no test:
`pytestmark = pytest.mark.apart`, for one that reads what its whole process
holds (test_stays_behind.py).

A worker of pytest's starts one interpreter for the file at its first such
test: pytest again, with the file collected and nothing run (`serve`). Each
test is a fork of that interpreter, which runs it as pytest runs any other
and sends its reports back, and the worker reports them as its own: the same
names, tracebacks and counts. What another file left in the worker is not
there, nor what an earlier test of the same file did.

With `--pdb` the tests run in the worker."""

import os
import pickle
import signal
import struct
import subprocess
import sys
import tempfile
import traceback

import pytest

_SERVING = []                   # the serving interpreter's two pipe ends
_SERVERS = {}                   # a worker's servers by test file


def _send(fd, obj):
    raw = pickle.dumps(obj)
    raw = struct.pack("<I", len(raw)) + raw
    while raw:
        raw = raw[os.write(fd, raw):]


def _read(fd, n):
    got = b""
    while len(got) < n:
        more = os.read(fd, n - len(got))
        if not more:
            return None
        got += more
    return got


def _take(fd):
    """What was sent, None where the other end is gone."""
    head = _read(fd, 4)
    raw = head and _read(fd, struct.unpack("<I", head)[0])
    return pickle.loads(raw) if raw else None


# -- the interpreter of a file -------------------------------------------------

class _Serves:
    """pytest's plugin there: the loop over the tests is the worker's asks."""

    @pytest.hookimpl(tryfirst=True)
    def pytest_runtestloop(self, session):
        asks, answers = _SERVING
        session.config._tmp_path_factory.getbasetemp()      # made once, for every fork
        items = {item.nodeid: item for item in session.items}
        _send(answers, sorted(items))
        while True:
            nodeid = _take(asks)
            if nodeid is None:
                return True
            _send(answers, _forked(session.config, items[nodeid]))


def _forked(config, item):
    """(the reports of `item`, run in a fork; the signal or status it ended
    by where it sent none; what it had written)."""
    back, out = os.pipe()
    sys.stdout.flush()
    sys.stderr.flush()
    pid = os.fork()
    if pid == 0:
        status = 1
        try:
            os.close(back)
            from _pytest.runner import runtestprotocol
            _send(out, [config.hook.pytest_report_to_serializable(config=config, report=r)
                        for r in runtestprotocol(item, log=False)])
            status = 0
        except BaseException:  # noqa: BLE001 -- told by the status, and on stderr
            traceback.print_exc()
            sys.stderr.flush()
        finally:
            os._exit(status)
    os.close(out)
    reports = _take(back)
    os.close(back)
    status = os.waitpid(pid, 0)[1]
    wrote = ""
    if reports is None:
        wrote = "".join(config.pluginmanager.getplugin("capturemanager").read_global_capture())
    return reports, status, wrote


def serve(asks, answers, args):
    _SERVING[:] = [asks, answers]
    return pytest.main(args, plugins=[_Serves()])


# -- the worker's side ------------------------------------------------------------

class _Server:
    def __init__(self, item):
        config = item.config
        asks, self.asks = os.pipe()
        self.answers, answers = os.pipe()
        self.out = tempfile.TemporaryFile()
        # The worker's own variables are not its: it is a run of its own.
        env = {k: v for k, v in os.environ.items() if not k.startswith("PYTEST_")}
        env["PYTEST_DISABLE_PLUGIN_AUTOLOAD"] = "1"
        args = ["-q", "-p", "no:cacheprovider", "--rootdir=%s" % config.rootpath,
                "--basetemp=%s" % (config._tmp_path_factory.getbasetemp() / ("apart_" + item.path.stem)),
                "--tb=%s" % config.getoption("tbstyle"), str(item.path)]
        self.proc = subprocess.Popen(
            [sys.executable, "-c", "import sys; sys.path.insert(0, %r); import apart; "
             "sys.exit(apart.serve(%d, %d, sys.argv[1:]))"
             % (os.path.dirname(os.path.abspath(__file__)), asks, answers)] + args,
            cwd=str(config.invocation_params.dir), env=env, pass_fds=(asks, answers),
            stdin=subprocess.DEVNULL, stdout=self.out, stderr=self.out)
        os.close(asks)
        os.close(answers)
        self.items = _take(self.answers)

    def said(self):
        self.out.seek(0)
        return self.out.read().decode(errors="replace")

    def run(self, nodeid):
        if self.items is None or nodeid not in self.items:
            return None, None, self.said()
        _send(self.asks, nodeid)
        return _take(self.answers) or (None, None, self.said())

    def close(self):
        os.close(self.asks)
        os.close(self.answers)
        self.proc.wait()
        self.out.close()


def _ended(item, status, wrote):
    """The report of a test that sent none."""
    if status is None:
        why = "the interpreter of %s (tests/apart.py) is gone or has no such test" % item.path.name
    elif os.WIFSIGNALED(status):
        why = "the test's process ended by %s" % signal.Signals(os.WTERMSIG(status)).name
    else:
        why = "the test's process ended with status %d" % os.WEXITSTATUS(status)
    return pytest.TestReport(item.nodeid, item.location, {}, "failed", "%s\n%s" % (why, wrote), "call")


def _run(item):
    """`item` run apart, its reports told as the worker's own."""
    hook, config = item.ihook, item.config
    server = _SERVERS.get(item.path)
    if server is None:
        server = _SERVERS[item.path] = _Server(item)
    hook.pytest_runtest_logstart(nodeid=item.nodeid, location=item.location)
    reports, status, wrote = server.run(item.nodeid)
    for data in reports or ():
        hook.pytest_runtest_logreport(
            report=config.hook.pytest_report_from_serializable(config=config, data=data))
    if reports is None:
        hook.pytest_runtest_logreport(report=_ended(item, status, wrote))
    hook.pytest_runtest_logfinish(nodeid=item.nodeid, location=item.location)


# conftest.py takes these two hooks by name.

@pytest.hookimpl(tryfirst=True)
def pytest_runtest_protocol(item):
    if (_SERVING or item.get_closest_marker("apart") is None
            or item.config.getoption("usepdb", False)):
        return None
    _run(item)
    return True


def pytest_sessionfinish():
    for server in _SERVERS.values():
        server.close()
    _SERVERS.clear()
