"""tools/ci_image: the containers preflight runs the host suite in (the
`host` stage, held to CI's host job) and every board's image builds in (the
`board` stage), and the refusal of both to fall back without Docker."""

import os
import re
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DOCKERFILE = (ROOT / "tools" / "ci_image" / "Dockerfile").read_text()
CI = (ROOT / ".github" / "workflows" / "ci.yml").read_text()


def test_the_image_is_the_runners_os_pinned_by_digest():
    host_job = CI.split("\n  host:\n")[1]
    assert "runs-on: ubuntu-latest" in host_job     # ubuntu-26.04, by the job logs
    assert re.search(r"^FROM ubuntu:26\.04@sha256:[0-9a-f]{64} AS base$", DOCKERFILE, re.M)
    assert re.findall(r"^FROM (\S+)", DOCKERFILE, re.M)[1:] == ["base", "base"]


def test_the_images_python_is_cis():
    (ci,) = set(re.findall(r'python-version: "(3\.\d+)"', CI))
    (pinned,) = set(re.findall(r"^ARG PYTHON=(3\.\d+)\.\d+$", DOCKERFILE, re.M))
    assert ci == pinned
    assert "SYSTEM_PYTHON=python%s" % pinned in \
        (ROOT / "tools" / "ci_image" / "run.sh").read_text()


def test_the_image_installs_what_ci_installs():
    for apt in re.findall(r"apt-get install -y --no-install-recommends ([\w -]+)", CI):
        for pkg in apt.split():
            assert re.search(r"\b%s\b" % re.escape(pkg), DOCKERFILE), pkg


def _path_without_docker(tmp_path):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    for tool in ("bash", "dirname", "mktemp", "rm", "env", "cat"):
        os.symlink(shutil.which(tool), bin_dir / tool)
    return str(bin_dir)


def test_preflight_fails_without_docker_rather_than_running_natively(tmp_path):
    env = dict(os.environ, PATH=_path_without_docker(tmp_path))
    r = subprocess.run(["bash", str(ROOT / "tools" / "preflight.sh"), "--full"],
                       cwd=ROOT, env=env, capture_output=True, text=True, timeout=60)
    assert r.returncode == 2, r.stdout + r.stderr
    assert "no docker" in r.stderr and "--native" in r.stderr
    assert "==" not in r.stdout, "a step ran before the refusal"


def test_preflights_host_suite_steps_run_in_the_container():
    text = (ROOT / "tools" / "preflight.sh").read_text()
    for name in ("suite (serial excluded)", "serial suite, alone",
                 "desktop MicroPython with the native usermods",
                 "tests that name a changed document"):
        line = re.search(r'step "%s"(?:[^\n]*\\\n)*[^\n]*' % re.escape(name), text).group(0)
        assert "${IN[@]}" in line or "${PYTEST[@]}" in line, name
    assert 'PYTEST=("${IN[@]}"' in text


# -- the board image ---------------------------------------------------------------

LIB = (ROOT / "tools" / "esp32_build_lib.sh").read_text()
IDF_PATCHES = (ROOT / "tools" / "esp32_idf_patches.sh").read_text()
BOARD_SH = (ROOT / "tools" / "ci_image" / "board.sh").read_text()


def _body(name, text=IDF_PATCHES):
    return re.search(r"^%s\(\) \{\n(.*?)^\}" % name, text, re.M | re.S).group(1)


def test_the_board_image_takes_esp_idf_from_the_pin_file():
    """The release and its commit are tools/upstream_pins.env's: the Dockerfile
    declares them with no value and board.sh passes the pin file's."""
    board = DOCKERFILE.split("\nFROM base AS board\n")[1]
    assert re.search(r"^ARG IDF_VER$", board, re.M)
    assert re.search(r"^ARG IDF_COMMIT$", board, re.M)
    assert not re.search(r"\bv\d+\.\d+\.\d+\b", board)
    assert 'test "$(git -C /opt/esp-idf rev-parse HEAD)" = "${IDF_COMMIT}"' in board
    assert 'source "${ROOT}/tools/upstream_pins.env"' in BOARD_SH
    assert '--build-arg IDF_VER="${MOYBYTE_IDF_VER}"' in BOARD_SH
    assert '--build-arg IDF_COMMIT="${MOYBYTE_IDF_COMMIT}"' in BOARD_SH


def test_the_board_images_esp_idf_carries_every_patch_a_board_takes():
    """moybyte_idf_patches, which the image's patch layer runs, calls every patcher
    that patches the ESP-IDF tree."""
    union = set(re.findall(r"^  (moybyte_patch_\w+)$", _body("moybyte_idf_patches"), re.M))
    patchers = {n for n in re.findall(r"^(moybyte_patch_\w+)\(\) \{", IDF_PATCHES, re.M)
                if 'patch -d "${IDF_DIR}"' in _body(n)}
    assert patchers and patchers == union
    # ...and they live in the file the image is named for, not in the lib.
    assert not [n for n in re.findall(r"^(moybyte_patch_\w+)\(\) \{", LIB, re.M)
                if 'patch -d "${IDF_DIR}"' in _body(n, LIB)]
    assert "source /tmp/moybyte/tools/esp32_idf_patches.sh; moybyte_idf_patches" in DOCKERFILE
    assert '"${ROOT}/tools/esp32_idf_patches.sh"' in BOARD_SH
    assert "esp32_build_lib.sh" not in BOARD_SH.split("image_key=")[0].split("inputs=")[1]


def test_the_host_images_name_leaves_out_the_board_stage():
    """An edit to the board stage leaves the host image, and its volumes, alone."""
    run = (ROOT / "tools" / "ci_image" / "run.sh").read_text()
    assert "sed '/^FROM base AS board$/,$d'" in run
    assert "--target host" in run and "--target board" in BOARD_SH


def test_a_build_in_the_image_keeps_its_records_on_the_host(monkeypatch):
    """A build's image record (docs/perf/image.md's source) and its timing go
    to the host's own folders, not into the compiler cache's volume under them."""
    monkeypatch.syspath_prepend(str(ROOT / "tools"))
    monkeypatch.delenv("MOYBYTE_IMAGE_DIR", raising=False)
    monkeypatch.delenv("MOYBYTE_TIMINGS", raising=False)
    import image_ledger
    import timings
    for path in (image_ledger.history_dir(), os.path.dirname(timings.log_path())):
        rel = os.path.relpath(path, os.path.expanduser("~"))
        assert '-v "${HOME}/%s:${CI_HOME}/%s"' % (rel, rel) in BOARD_SH, rel


def _fake_build(tmp_path):
    sh = tmp_path / "build.sh"
    sh.write_text("set -euo pipefail\nREPO_ROOT='%s'\n"
                  "source \"$REPO_ROOT/tools/esp32_build_lib.sh\"\n"
                  "echo built here \"$@\"\n" % ROOT)
    return sh


def test_a_board_build_enters_the_image_and_never_falls_back(tmp_path):
    sh = _fake_build(tmp_path)
    env = {k: v for k, v in os.environ.items() if k not in ("MOYBYTE_BUILD_NATIVE", "MOYBYTE_IN_IMAGE")}
    env["PATH"] = _path_without_docker(tmp_path)
    for tool in ("id", "git", "sed", "sha256sum", "cut", "ls", "nproc", "basename"):
        os.symlink(shutil.which(tool), Path(env["PATH"]) / tool)
    r = subprocess.run(["bash", str(sh), "x"], cwd=tmp_path, env=env,
                       capture_output=True, text=True, timeout=60)
    assert r.returncode == 2, r.stdout + r.stderr
    assert "no docker" in r.stderr and "MOYBYTE_BUILD_NATIVE=1" in r.stderr
    assert "built here" not in r.stdout


def test_a_native_build_is_chosen_and_runs_here(tmp_path):
    sh = _fake_build(tmp_path)
    r = subprocess.run(["bash", str(sh), "x"], cwd=tmp_path, capture_output=True, text=True,
                       env=dict(os.environ, MOYBYTE_BUILD_NATIVE="1",
                                MOYBYTE_TIMINGS=str(tmp_path / "t.csv")), timeout=60)
    assert r.returncode == 0, r.stderr
    assert "built here x" in r.stdout


def test_one_commit_stamps_one_epoch_and_a_changed_tree_stamps_now(tmp_path):
    """SOURCE_DATE_EPOCH (gcc's __DATE__ and __TIME__, a beta's version) is the
    commit's time while the tree is the commit, so two builds of it agree."""
    env = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t",
               GIT_COMMITTER_EMAIL="t@t", GIT_COMMITTER_DATE="@1700000000 +0000")
    env.pop("SOURCE_DATE_EPOCH", None)
    (tmp_path / "f").write_text("x")
    for args in (("init", "-q"), ("add", "f"), ("commit", "-q", "-m", "c")):
        subprocess.run(["git", "-C", str(tmp_path)] + list(args), check=True, env=env)
    epoch = ['bash', '-c', 'source "%s/tools/esp32_build_lib.sh"; REPO_ROOT="%s"; '
             'moybyte_build_epoch; echo "$SOURCE_DATE_EPOCH"' % (ROOT, tmp_path)]
    assert subprocess.run(epoch, env=env, capture_output=True, text=True).stdout.split() == ["1700000000"]
    (tmp_path / "f").write_text("y")
    later = int(subprocess.run(epoch, env=env, capture_output=True, text=True).stdout)
    assert later > 1700000000
    env["SOURCE_DATE_EPOCH"] = "5"
    assert subprocess.run(epoch, env=env, capture_output=True, text=True).stdout.split() == ["5"]


def test_an_older_cpu_gets_a_python_it_runs_in_an_image_tagged_for_it():
    """The actions build of Python needs x86-64-v2; on a CPU without it both
    scripts build the base stage with PYTHON_ISA=v1 (python-build-standalone's
    baseline build of the same release) and say so in the tag."""
    (pinned,) = re.findall(r"^ARG PYTHON=(\S+)$", DOCKERFILE, re.M)
    v1 = re.search(r"^ARG PYTHON_V1_URL=(\S+)$", DOCKERFILE, re.M).group(1)
    assert "python-build-standalone" in v1 and "cpython-%s%%2B" % pinned in v1
    assert "x86_64-unknown-linux-gnu-install_only" in v1          # the baseline, not _v2/_v3
    assert re.search(r"^ARG PYTHON_V1_SHA256=[0-9a-f]{64}$", DOCKERFILE, re.M)
    assert re.search(r"^ARG PYTHON_ISA=v2$", DOCKERFILE, re.M)
    for script in ("run.sh", "board.sh"):
        text = (ROOT / "tools" / "ci_image" / script).read_text()
        assert '--build-arg PYTHON_ISA="${isa}"' in text, script
        assert '$(ci_isa_suffix "${isa}")"' in text, script
    isa = ROOT / "tools" / "ci_image" / "isa.sh"
    out = subprocess.run(["bash", "-c", 'source "%s"; ci_python_isa; ci_isa_suffix v2; echo; '
                          'ci_isa_suffix v1; echo; MOYBYTE_IMAGE_ISA=v1 ci_python_isa' % isa],
                         capture_output=True, text=True).stdout.split("\n")
    assert out[0] in ("v1", "v2") and out[1:4] == ["", "-v1", "v1"]
