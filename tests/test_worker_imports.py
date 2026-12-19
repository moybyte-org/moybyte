"""The worker's reach into the VM (firmware/web_runner/worker.js): every
web_boot function it takes by `mp.globals.get` is one its boot script
imports into the globals, and one web_boot defines. A name it takes and
never imported is `undefined`, which the worker reads as "this console has
none" and goes quiet: the page's POST /open (THE TWO WRITERS) never left a
page that way."""

import ast
import re

from web_e2e import RUNNER

WORKER = (RUNNER / "worker.js").read_text()


def _imported():
    m = re.search(r'"from web_boot import (.*?)"\);', WORKER, re.S)
    assert m, "worker.js has no `from web_boot import` line"
    return {n.strip() for n in re.sub(r'"\s*\+\s*"', "", m.group(1)).split(",")}


def test_every_global_the_worker_takes_is_one_its_boot_imports():
    taken = set(re.findall(r'mp\.globals\.get\("([A-Za-z0-9_]+)"\)', WORKER))
    # a `_moy_` name is one a runPython of the worker's own assigns
    missing = sorted(n for n in taken if not n.startswith("_") and n not in _imported())
    assert not missing, missing


def test_every_name_the_boot_imports_is_one_web_boot_defines():
    tree = ast.parse((RUNNER / "web_boot.py").read_text())
    defined = {n.name for n in tree.body if isinstance(n, ast.FunctionDef)}
    defined |= {t.id for n in tree.body if isinstance(n, ast.Assign)
                for t in n.targets if isinstance(t, ast.Name)}
    assert not sorted(_imported() - defined), sorted(_imported() - defined)
