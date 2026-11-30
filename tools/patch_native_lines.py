#!/usr/bin/env python3
"""A native function raises where bytecode raises, and names its line.

    python3 tools/patch_native_lines.py <micropython checkout>

The Player compiles a Python cart's top-level functions with the native
emitter (`player_fit._nativize`, #67). Stock native code differs from
bytecode in two ways a cart author meets:

- It never checks that a local is bound. A function that assigns a name it
  meant as a global (`x += 1` without `global x`) reads its unbound local as
  a NULL object, and the next runtime call on it loads from address 0: a
  fault that took the whole console down (a P4's "Load access fault ...
  at 00000000" in mp_task). Bytecode raises
  `NameError: local variable referenced before assignment`.
- It adds nothing to a traceback, so an error in it named no line on a
  board, where the host's CPython names the line.

With this patch a native function (not viper, not when saving persistent
code, not on x86-32 whose call table is sized by the stock entries) is
wrapped in the global exception handler stock already gives every
function that reads a global, which is nearly every cart function, now
without stock's skip of the handler when its globals are the caller's. Each
statement stores its line in a slot of the frame; the handler adds that
line to the exception's traceback, as the VM does for a bytecode frame,
before raising it on. Every load of a local or a closed-over cell jumps,
when it reads NULL, to a stub placed before the body that raises the
bytecode's NameError. The traceback entry is `mp_native_traceback`, a new
last entry of `mp_fun_table`, so no index the dynamic runtime's modules
use moves; the stub calls the table's `raise_msg`.

What it costs: a store of an immediate per statement, a branch per local
read, and a native call's nlr push and pop where stock skipped them.

Applied by `moybyte_patch_native_lines` in tools/esp32_build_lib.sh and by
`make unix-micropython`. All-or-nothing: every hunk must match exactly once
or nothing is written and the exit is non-zero, naming the hunk. A tree
already carrying the marker is left as it is.
"""

from __future__ import annotations

import os
import sys

MARKER = "Moybyte: native lines"

_MSG = "local variable referenced before assignment"

HUNKS = [
    ("py/emitnative.c", "handler",
     "#define NEED_GLOBAL_EXC_HANDLER(emit) ((emit)->scope->exc_stack_size > 0 \\\n"
     "    || ((emit)->scope->scope_flags & (MP_SCOPE_FLAG_GENERATOR | MP_SCOPE_FLAG_REFGLOBALS)))\n",
     "// %s (tools/patch_native_lines.py): a native function checks that\n"
     "// a local it reads is bound (NATIVE_BOUND), and one that is not a generator\n"
     "// keeps its line in a frame slot and adds it to the traceback of what it\n"
     "// raises (NATIVE_LINES), as a bytecode frame does.\n"
     "#if MICROPY_PERSISTENT_CODE_SAVE || N_X86\n"
     "#define NATIVE_BOUND(emit) (0)\n"
     "#define NATIVE_LINES(emit) (0)\n"
     "#else\n"
     "#define NATIVE_BOUND(emit) (!(emit)->do_viper_types)\n"
     "#define NATIVE_LINES(emit) (!(emit)->do_viper_types \\\n"
     "    && !((emit)->scope->scope_flags & MP_SCOPE_FLAG_GENERATOR))\n"
     "#endif\n"
     "#define MP_F_RAISE_MSG_IDX (offsetof(mp_fun_table_t, raise_msg) / sizeof(uintptr_t))\n"
     "#define MP_F_NATIVE_TRACEBACK_IDX (offsetof(mp_fun_table_t, native_traceback) / sizeof(uintptr_t))\n"
     "\n"
     "#define NEED_GLOBAL_EXC_HANDLER(emit) ((emit)->scope->exc_stack_size > 0 \\\n"
     "    || ((emit)->scope->scope_flags & (MP_SCOPE_FLAG_GENERATOR | MP_SCOPE_FLAG_REFGLOBALS)) \\\n"
     "    || NATIVE_LINES(emit))\n" % MARKER),
    ("py/emitnative.c", "emit_t",
     "    uint *label_slot;\n"
     "    uint exit_label;\n",
     "    uint *label_slot;\n"
     "    uint exit_label;\n"
     "    uint unbound_label;       // the stub a NULL local jumps to (NATIVE_BOUND)\n"
     "    mp_uint_t line_idx;       // the frame's line slot (NATIVE_LINES)\n"),
    ("py/emitnative.c", "line slot",
     "        if (NEED_THROW_VAL(emit)) {\n"
     "            emit->code_state_start += 2;\n"
     "        } else if (NEED_EXC_HANDLER_UNWIND(emit)) {\n"
     "            emit->code_state_start += 1;\n"
     "        }\n",
     "        if (NEED_THROW_VAL(emit)) {\n"
     "            emit->code_state_start += 2;\n"
     "        } else if (NEED_EXC_HANDLER_UNWIND(emit)) {\n"
     "            emit->code_state_start += 1;\n"
     "        }\n"
     "        if (NATIVE_LINES(emit)) {\n"
     "            emit->line_idx = emit->code_state_start;\n"
     "            emit->code_state_start += 1;  // for the line the frame is at\n"
     "        }\n"),
    ("py/emitnative.c", "set_source_line",
     "static void emit_native_set_source_line(emit_t *emit, mp_uint_t source_line) {\n"
     "    (void)emit;\n"
     "    (void)source_line;\n"
     "}\n",
     "static void need_reg_single(emit_t *emit, int reg_needed, int skip_stack_pos);\n"
     "\n"
     "static void emit_native_set_source_line(emit_t *emit, mp_uint_t source_line) {\n"
     "    if (NATIVE_LINES(emit)) {\n"
     "        // the line this frame is at, for its traceback\n"
     "        need_reg_single(emit, REG_TEMP0, 0);\n"
     "        ASM_MOV_REG_IMM(emit->as, REG_TEMP0, source_line);\n"
     "        ASM_MOV_LOCAL_REG(emit->as, emit->line_idx, REG_TEMP0);\n"
     "    }\n"
     "}\n"),
    ("py/emitnative.c", "labels",
     "    emit->exit_label = *emit->label_slot;\n"
     "\n"
     "    if (NEED_GLOBAL_EXC_HANDLER(emit)) {\n",
     "    emit->exit_label = *emit->label_slot;\n"
     "    emit->unbound_label = *emit->label_slot + 6;  // compile.c reserves it\n"
     "\n"
     "    if (NEED_GLOBAL_EXC_HANDLER(emit)) {\n"
     "        if (NATIVE_LINES(emit)) {\n"
     "            ASM_MOV_LOCAL_MP_OBJ_NULL(emit->as, emit->line_idx, REG_TEMP0);  // no line yet\n"
     "        }\n"),
    ("py/emitnative.c", "entry skip",
     "            if (!(emit->scope->scope_flags & MP_SCOPE_FLAG_GENERATOR)) {\n"
     "                // Optimisation: if globals didn't change don't push the nlr context\n",
     "            if (!(emit->scope->scope_flags & MP_SCOPE_FLAG_GENERATOR) && !NATIVE_LINES(emit)) {\n"
     "                // Optimisation: if globals didn't change don't push the nlr context\n"),
    ("py/emitnative.c", "raise",
     "        } else {\n"
     "            // Re-raise exception out to caller\n"
     "            ASM_MOV_REG_LOCAL(emit->as, REG_ARG_1, LOCAL_IDX_EXC_VAL(emit));\n"
     "            emit_call(emit, MP_F_NATIVE_RAISE);\n"
     "        }\n",
     "        } else {\n"
     "            if (NATIVE_LINES(emit)) {\n"
     "                // The line it stopped at, into the traceback\n"
     "                ASM_MOV_REG_LOCAL(emit->as, REG_ARG_1, LOCAL_IDX_EXC_VAL(emit));\n"
     "                ASM_MOV_REG_LOCAL(emit->as, REG_ARG_2, emit->line_idx);\n"
     "                ASM_MOV_REG_LOCAL(emit->as, REG_ARG_3, LOCAL_IDX_FUN_OBJ(emit));\n"
     "                emit_native_mov_reg_qstr(emit, REG_ARG_4, emit->scope->simple_name);\n"
     "                ASM_CALL_IND(emit->as, MP_F_NATIVE_TRACEBACK_IDX);\n"
     "            }\n"
     "            // Re-raise exception out to caller\n"
     "            ASM_MOV_REG_LOCAL(emit->as, REG_ARG_1, LOCAL_IDX_EXC_VAL(emit));\n"
     "            emit_call(emit, MP_F_NATIVE_RAISE);\n"
     "        }\n"
     "\n"
     "        if (NATIVE_BOUND(emit)) {\n"
     "            // A local read while unbound jumps here (load_fast): the handler\n"
     "            // above never falls through, so this runs only by that jump.\n"
     "            mp_asm_base_label_assign(&emit->as->base, emit->unbound_label);\n"
     "            ASM_MOV_REG_IMM(emit->as, REG_ARG_1, (mp_uint_t)&mp_type_NameError);\n"
     "            ASM_MOV_REG_IMM(emit->as, REG_ARG_2, (mp_uint_t)MP_ERROR_TEXT(\"%s\"));\n"
     "            ASM_CALL_IND(emit->as, MP_F_RAISE_MSG_IDX);\n"
     "        }\n" % _MSG),
    ("py/emitnative.c", "exit skip",
     "            if (emit->scope->exc_stack_size == 0) {\n"
     "                // Optimisation: if globals didn't change then don't restore them and don't do nlr_pop\n",
     "            if (emit->scope->exc_stack_size == 0 && !NATIVE_LINES(emit)) {\n"
     "                // Optimisation: if globals didn't change then don't restore them and don't do nlr_pop\n"),
    ("py/emitnative.c", "exit label",
     "            if (emit->scope->exc_stack_size == 0) {\n"
     "                // Destination label for above optimisation\n",
     "            if (emit->scope->exc_stack_size == 0 && !NATIVE_LINES(emit)) {\n"
     "                // Destination label for above optimisation\n"),
    ("py/emitnative.c", "load_fast",
     "    emit_native_pre(emit);\n"
     "    if (local_num < MAX_REGS_FOR_LOCAL_VARS && CAN_USE_REGS_FOR_LOCALS(emit)) {\n"
     "        emit_post_push_reg(emit, vtype, reg_local_table[local_num]);\n"
     "    } else {\n"
     "        need_reg_single(emit, REG_TEMP0, 0);\n"
     "        emit_native_mov_reg_state(emit, REG_TEMP0, LOCAL_IDX_LOCAL_VAR(emit, local_num));\n"
     "        emit_post_push_reg(emit, vtype, REG_TEMP0);\n"
     "    }\n",
     "    emit_native_pre(emit);\n"
     "    if (local_num < MAX_REGS_FOR_LOCAL_VARS && CAN_USE_REGS_FOR_LOCALS(emit)) {\n"
     "        if (NATIVE_BOUND(emit)) {\n"
     "            ASM_JUMP_IF_REG_ZERO(emit->as, reg_local_table[local_num], emit->unbound_label, false);\n"
     "        }\n"
     "        emit_post_push_reg(emit, vtype, reg_local_table[local_num]);\n"
     "    } else {\n"
     "        need_reg_single(emit, REG_TEMP0, 0);\n"
     "        emit_native_mov_reg_state(emit, REG_TEMP0, LOCAL_IDX_LOCAL_VAR(emit, local_num));\n"
     "        if (NATIVE_BOUND(emit)) {\n"
     "            ASM_JUMP_IF_REG_ZERO(emit->as, REG_TEMP0, emit->unbound_label, false);\n"
     "        }\n"
     "        emit_post_push_reg(emit, vtype, REG_TEMP0);\n"
     "    }\n"),
    ("py/emitnative.c", "load_deref",
     "    ASM_LOAD_REG_REG_OFFSET(emit->as, REG_RET, reg_base, 1);\n"
     "    // closed over vars are always Python objects\n",
     "    ASM_LOAD_REG_REG_OFFSET(emit->as, REG_RET, reg_base, 1);\n"
     "    if (NATIVE_BOUND(emit)) {\n"
     "        ASM_JUMP_IF_REG_ZERO(emit->as, REG_RET, emit->unbound_label, false);\n"
     "    }\n"
     "    // closed over vars are always Python objects\n"),
    ("py/compile.c", "labels",
     "    reserve_labels_for_native(comp, 6); // used by native's start_pass\n",
     "    reserve_labels_for_native(comp, 7); // used by native's start_pass (%s: the 7th)\n"
     % MARKER),
    ("py/nativeglue.h", "table",
     "    const mp_obj_fun_builtin_var_t *stream_write_obj;\n"
     "} mp_fun_table_t;\n",
     "    const mp_obj_fun_builtin_var_t *stream_write_obj;\n"
     "    // %s: last, so no index above moves\n"
     "    void (*native_traceback)(mp_obj_t exc, size_t line, const void *fun, qstr block);\n"
     "} mp_fun_table_t;\n" % MARKER),
    ("py/nativeglue.c", "include",
     "#include \"py/nativeglue.h\"\n",
     "#include \"py/nativeglue.h\"\n"
     "#include \"py/objfun.h\"\n"),
    ("py/nativeglue.c", "helper",
     "const mp_fun_table_t mp_fun_table = {\n",
     "// %s: a native frame's line, into the traceback of what it raises.\n"
     "// The file is the function's module's, read as the VM reads a bytecode\n"
     "// frame's (py/vm.c), and the constant GeneratorExit is left as it is there.\n"
     "static void mp_native_traceback(mp_obj_t exc, size_t line, const void *fun_in, qstr block) {\n"
     "    const mp_obj_fun_bc_t *fun = fun_in;\n"
     "    if (line == 0 || exc == MP_OBJ_FROM_PTR(&mp_const_GeneratorExit_obj)\n"
     "        || !mp_obj_is_exception_instance(exc)) {\n"
     "        return;\n"
     "    }\n"
     "    #if MICROPY_EMIT_BYTECODE_USES_QSTR_TABLE\n"
     "    qstr file = fun->context->constants.qstr_table[0];\n"
     "    #else\n"
     "    qstr file = fun->context->constants.source_file;\n"
     "    #endif\n"
     "    mp_obj_exception_add_traceback(exc, file, line, block);\n"
     "}\n"
     "\n"
     "const mp_fun_table_t mp_fun_table = {\n" % MARKER),
    ("py/nativeglue.c", "entry",
     "    &mp_stream_write_obj,\n"
     "};\n"
     "\n"
     "#elif",
     "    &mp_stream_write_obj,\n"
     "    mp_native_traceback,\n"
     "};\n"
     "\n"
     "#elif"),
]


def apply(mpy_dir):
    """Patch the checkout under `mpy_dir`; returns "patched", "already", or
    raises SystemExit naming the hunk that did not match exactly once."""
    paths = sorted({f for f, _, _, _ in HUNKS})
    texts = {}
    for rel in paths:
        with open(os.path.join(mpy_dir, rel), encoding="utf-8") as fh:
            texts[rel] = fh.read()
    if all(MARKER in texts[rel] for rel in paths):
        return "already"
    for rel, name, old, new in HUNKS:
        n = texts[rel].count(old)
        if n != 1:
            sys.exit("!! native lines patch did not apply -- %s hunk %r matches %d "
                     "times (the stock lines changed shape); nothing written"
                     % (rel, name, n))
        texts[rel] = texts[rel].replace(old, new)
    for rel in paths:
        with open(os.path.join(mpy_dir, rel), "w", encoding="utf-8") as fh:
            fh.write(texts[rel])
    return "patched"


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("mpy_dir", help="the MicroPython checkout to patch (its py/)")
    a = ap.parse_args(argv)
    if apply(a.mpy_dir) == "patched":
        print("== patched py/emitnative.c: a native function raises where bytecode "
              "raises, and names its line")
    return 0


if __name__ == "__main__":
    sys.exit(main())
