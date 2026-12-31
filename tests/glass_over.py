"""A run of the on-glass suite that can't go on ends with one failure, and
every check after it is not run: skipped, its reason headed NOT_RUN, which the
board pass counts in a column of its own (tools/suite_counts.py) and never as
a pass.

Two things stop checks that way. `end` ends the run whole: the console does not
come back to its desk (`on_glass.ready`). And a fixture that more than one check shares fails once:
pytest raises its error again for each check that asks for it, and only the
first says so.

A console that was away from its desk and came back is no failure; `brought`
notes it, and the check it was found before carries it as a property of its
report. And each folder taken off the console's store, or left there for
somebody to look at, is a line at the run's end and a property of the run
(`stored`).

tests/glass/conftest.py registers this module as a plugin."""

import sys
import warnings
from pathlib import Path

import pytest
from _pytest.junitxml import xml_key

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
from suite_counts import BROUGHT, ENDED, NOT_RUN, STORE  # noqa: E402


class RUN:
    why = None                      # why the run is over
    told = False                    # its one failure is in a report
    raised = []                     # (a setup's error, the check it stopped first)
    brought = []                    # what `brought` noted since the last report
    stored = []                     # what became of the store's folders


def end(why):
    """The run ends at this check, with this failure."""
    RUN.why = RUN.why or why
    pytest.fail(why, pytrace=False)


def brought(found):
    """The console was away from its desk (`found`) and is back at it."""
    RUN.brought.append(str(found))


def stored(line):
    """What a session did with the folders on its console's store."""
    print("the store " + line)
    RUN.stored.append(line)


@pytest.hookimpl(tryfirst=True)
def pytest_runtest_setup(item):
    if RUN.why:
        pytest.skip(NOT_RUN + RUN.why)


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    rep = (yield).get_result()
    if rep.when == "teardown":
        rep.user_properties += [(BROUGHT, text) for text in RUN.brought]
        RUN.brought.clear()
    if not rep.failed:
        return
    if RUN.why and RUN.told:
        # What a fixture's end met on a console that is gone.
        warnings.warn("after the run's end, %s: %s" % (item.nodeid, call.excinfo.value))
        rep.outcome, rep.longrepr = "passed", None
    elif RUN.why:
        RUN.told = True
    elif rep.when == "setup":
        first = [n for exc, n in RUN.raised if exc is call.excinfo.value]
        if not first:
            RUN.raised.append((call.excinfo.value, item.nodeid))
            return
        rep.outcome = "skipped"
        rep.longrepr = (str(item.path), 0, "Skipped: %swhat stopped %s stops it too"
                        % (NOT_RUN, first[0]))


@pytest.hookimpl(tryfirst=True)     # the XML is written by pytest's own
def pytest_sessionfinish(session):
    if RUN.why:
        session.exitstatus = ENDED
    xml = session.config.stash.get(xml_key, None)
    for line in RUN.stored if xml else ():
        xml.add_global_property(STORE, line)


def pytest_terminal_summary(terminalreporter):
    for line in RUN.stored:
        terminalreporter.write_line("the store " + line)
