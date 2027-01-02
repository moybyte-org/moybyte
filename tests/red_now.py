"""A failure's reason as it happens, each line behind `RED | `: pytest keeps
its own report for the end, an hour away in a board's suite.
`tools/preflight.sh`'s steps pass these lines on while they run."""

MARK = "RED | "
SAID = 12           # lines of each part; the whole report is pytest's, at the end
_reporter = [None]


def pytest_sessionstart(session):
    _reporter[0] = session.config.pluginmanager.get_plugin("terminalreporter")


def reason(report):
    """The lines worth reading now: what was asserted, where, and the last
    the test printed."""
    text = report.longreprtext.splitlines()
    why = [line for line in text if line.startswith("E  ")] or text[-SAID:]
    crash = getattr(report.longrepr, "reprcrash", None)
    where = ["%s:%s" % (crash.path, crash.lineno)] if crash is not None else []
    return why[:SAID] + where + report.capstdout.splitlines()[-SAID:]


def pytest_runtest_logreport(report):
    out = _reporter[0]
    if out is None or not report.failed:        # (an xdist worker has none: its controller says it)
        return
    out.write_line("")                          # (off the row of dots)
    for line in ["%s (%s)" % (report.nodeid, report.when)] + reason(report):
        out.write_line(MARK + line)
