"""What the Editor's undo steps hold on the boards' MicroPython, in the boards'
object model (32-bit words): the largest Blocks game's whole programs, a map
filled over and over, the biggest sprite painted full. The session, its saves
included, runs as tests/test_junior_micropython.py's does; what a tab's steps
hold is the heap that comes back as they are dropped.
"""

import json
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import test_frame_alloc as FA  # noqa: E402
from test_junior_micropython import CART, DRIVER  # noqa: E402
from unix_mp import require_unix_mp  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent

SESSION = r'''
        import gc
        app = ws.editor_app
        app.leave_junior()
        steps(10)
        info["held"] = {}
        info["ms"] = {}

        def edits(tab, n, edit):
            ws.text.set_menu_view(tab)
            steps(4)
            t = []
            for i in range(n):
                t0 = time.ticks_us()
                edit(i)
                ws.history._seal_active_local()
                t.append(time.ticks_diff(time.ticks_us(), t0))
                if i % 9 == 8:
                    verb(tab + "_save", app.save_current, 1)
            h = ws.history.active_history()
            n = len(h._undo)
            gc.collect()
            a = gc.mem_alloc()
            said = sum(h._costs)
            # a program's texts stand outside the heap (moy_store.tree_text), one for two steps
            texts = {id(x): len(x) for op in h._undo for x in op[1:]} if tab == "blocks" else {}
            h.clear()
            gc.collect()
            info["held"][tab] = [n, a - gc.mem_alloc() + sum(texts.values()), said, h.max_cost]
            info["ms"][tab] = sorted(t)[len(t) // 2] / 1000

        def block(i):
            be = ws.block_ui.blocks_ed
            be.cur = [k for k, r in enumerate(be.rows) if r.kind == "block"][3]
            be.insert_block("cls", {"color": ("red", "blue")[i % 2]})
        import editors_block
        gc.collect()
        a = gc.mem_alloc()
        tree = editors_block.tree_clone(ws.block_ui.blocks_ed.program)
        gc.collect()
        info["tree"] = gc.mem_alloc() - a
        tree = None
        edits("blocks", 60, block)

        def fill(i):
            me = ws.map_ui.mapedit
            tm = me.tilemap
            me.begin_edit()
            for k in range(tm.w * tm.h):
                me._set(k % tm.w, k // tm.w, 1 + i % 7)
            me.end_edit()
        edits("map", 40, fill)

        def sprite(i):
            pe = ws.paint
            pe.n, pe.size, pe.color = 0, 3, 1 + i % 14
            pe.begin_stroke()
            for y in range(24):
                for x in range(24):
                    pe.paint(x, y)
            pe.end_stroke()
        edits("paint", 40, sprite)
        print("RESULT " + json.dumps(info))
'''


def test_what_undo_holds_is_its_budget(tmp_path):
    exe = require_unix_mp(
        "moycore", "moy_gfx", "moy_audio", board_model=True,
        why="what the undo steps hold is the boards' MicroPython's to say: a "
            "CPython object is several times a board's.")
    FA._stage(tmp_path, exe, desk=True)
    shutil.copytree(CART, tmp_path / "carts" / CART.name)
    shutil.copy(ROOT / "native" / "moy_ui" / "icons" / "junior" / "junior.moyjr", tmp_path)
    head = DRIVER[:DRIVER.index("        app = ws.editor_app\n")]
    tail = DRIVER[DRIVER.index("    except BaseException as exc:"):]
    script = tmp_path / "driver.py"
    script.write_text((head + SESSION + tail).replace("@ROOT@", repr(str(tmp_path))))
    out = subprocess.run([exe, "-X", "heapsize=64M", str(script)],
                         stdin=subprocess.PIPE, capture_output=True, text=True, timeout=600)
    text = out.stdout + out.stderr
    info = next((json.loads(line[7:]) for line in text.splitlines()
                 if line.startswith("RESULT ")), None)
    assert info is not None, "the driver reported nothing:\n" + text[-4000:]
    assert not info["errors"], (info["errors"][:3], text[-3000:])
    print(info["tree"], info["held"], info["ms"])
    for tab, (n, held, said, budget) in info["held"].items():
        assert n >= 3, (tab, info)
        assert held <= budget * 5 // 4, (tab, info)
        assert abs(held - said) <= budget // 4, (tab, info)
