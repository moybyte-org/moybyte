"""tools/preflight.sh's flags: its usage is asked for without a run, and a flag it has not runs
nothing."""
import os
import shutil
import subprocess

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FLAGS = ("--web", "--no-web", "--full", "--firmware", "--no-firmware", "--quick", "--native", "--help")


def _run(tmp_path, *flags):
    """The script in a tree of its own, whose Python and Docker say that they were asked."""
    tools, venv, bins = tmp_path / "tools", tmp_path / ".venv" / "bin", tmp_path / "bin"
    for d in (tools, venv, bins):
        d.mkdir(parents=True)
    shutil.copy(os.path.join(ROOT, "tools", "preflight.sh"), tools)
    for f in (venv / "python", bins / "docker", bins / "git", bins / "make"):
        f.write_text('#!/bin/sh\necho "$0 $*" >> "%s"\nexit 1\n' % (tmp_path / "asked"))
        f.chmod(0o755)
    p = subprocess.run(["bash", str(tools / "preflight.sh")] + list(flags), cwd=tmp_path, text=True,
                       capture_output=True, timeout=60,
                       env=dict(os.environ, PATH=str(bins) + os.pathsep + os.environ["PATH"]))
    return p, (tmp_path / "asked").exists()


@pytest.mark.parametrize("flags", (("--help",), ("-h",), ("--web", "--help")))
def test_the_usage_is_printed_and_nothing_runs(tmp_path, flags):
    p, asked = _run(tmp_path, *flags)
    assert p.returncode == 0 and not asked
    assert p.stdout.startswith("The gate before every push")
    assert all("tools/preflight.sh %s " % f in p.stdout for f in FLAGS), p.stdout
    assert len(p.stdout.splitlines()) < 25


@pytest.mark.parametrize("flags", (("--hlep",), ("--quick", "web"), ("",)))
def test_a_flag_it_has_not_runs_nothing(tmp_path, flags):
    p, asked = _run(tmp_path, *flags)
    assert p.returncode == 2 and not asked
    assert "nothing was run" in p.stderr and "tools/preflight.sh --web" in p.stderr and not p.stdout
