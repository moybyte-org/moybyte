#!/usr/bin/env python3
# Map (grep -n a name to jump there):
#   -- the hunks        each file's stock text and its replacement, in order
#   _stock              a file as the checkout's git HEAD has it
#   apply               write every patched file, all or nothing
#   main                the command line
"""A native function raises where bytecode raises, names its line, and can be
stopped in a loop.

    python3 tools/patch_native_lines.py <micropython checkout>

The Player compiles a Python cart's top-level functions with the native
emitter (`player_fit._nativize`, #67). Stock native code differs from
bytecode in three ways a cart author meets:

- It never checks that a local is bound. A function that assigns a name it
  meant as a global (`x += 1` without `global x`) reads its unbound local as
  a NULL object, and the next runtime call on it loads from address 0: a
  fault that took the whole console down (a P4's "Load access fault ...
  at 00000000" in mp_task). Bytecode raises
  `NameError: local variable referenced before assignment`.
- It adds nothing to a traceback, so an error in it named no line on a
  board, where the host's CPython names the line.
- Its loops take no pending exception, which bytecode takes at every jump: a
  `while True:` that calls nothing ran until the task watchdog restarted the
  console.

With this patch, on the three architectures that run carts (Xtensa windowed,
RV32, and the host's x86-64; never when saving persistent code):

- A native (not viper) function's read of a local, or of a closed-over cell,
  that may be unbound branches over a call to `mp_fun_table.native_unbound`,
  which raises the bytecode's NameError; the call's return address names the
  read's line. A local is known bound where every path to the read stored it
  (arguments, cells and free variables from the start; native code's `del`
  stores None, so a local once bound stays bound): the emitter carries that
  set through the function, intersecting it at each label with the jumps
  recorded to it, and only the reads it cannot prove bound carry the check.
- A native non-generator function enters through
  `mp_fun_table.native_frame_enter`, which runs the stock argument setup and
  then writes a mark in a frame slot just below its code_state (the slot's
  own address XOR a constant), and its exit overwrites the mark. Its prelude
  carries, inside the code-info block, the mark's local index and its
  stack-pointer offset, the machine code's length, and a table from machine
  code offset to line in the bytecode's line-info format, written where the
  line rises as bytecode writes it. Nothing is stored per statement.
- The top of every loop in a native (not viper) function, the label a jump goes
  back to, reads `mp_native_go` through `mp_fun_table.native_go` and branches
  over a call to `native_loop_stop`, which takes what is pending. The console's
  runaway watch (native/moy_play/moy_play.h) clears the word as it stops a cart.
- `nlr_jump` (MP_NLR_JUMP_HEAD) calls `mp_native_unwind` before it jumps,
  while every frame it leaves is still on the stack. It scans the stack
  from its own frame up to the target nlr_buf for marks: each marked frame
  below the target is being unwound, and the one whose mark sits where its
  own nlr_buf puts it is the target's owner, its handler about to run. Each
  gets a traceback entry, innermost first as the VM adds them, at the line
  of the return address of the call it made: the callee's saved return
  address just below the frame's stack pointer (RV32, by GCC's frame
  layout, checked to follow the emitter's c.jalr), the call's pushed return
  address (x86-64), or the register-window chain (Xtensa, after
  `esp_backtrace_get_start` spills it). An unwound frame's mark is cleared;
  an owner's is marked as already named, so its re-raise does not name it
  twice. The stock handler and its skipped nlr push for a call within the
  module stay as they are.

What it costs: a compare and a branch over a call at each read it cannot
prove bound, two loads and a branch each turn of a loop, a slot and the call through the entry wrapper per native call,
a store at its exit, and the table in the prelude (outside executable memory
on Xtensa); the scan runs only as an exception is raised.

Applied by `moybyte_patch_native_lines` in tools/esp32_build_lib.sh and by
`make unix-micropython`. All-or-nothing: every hunk must match exactly once
or nothing is written and the exit is non-zero, naming the hunk. The files
are written from the checkout's own copies (git HEAD, the pinned tag; no
other patcher touches them), so a tree already carrying this version is left
as it is and one carrying any other is brought to this one.
"""

from __future__ import annotations

import os
import subprocess
import sys

MARKER = "Moybyte: native line table"

# Every file an earlier version of this patch touched.
OLD_FILES = ("py/emitnative.c", "py/compile.c", "py/nativeglue.h", "py/nativeglue.c")

_MSG = "local variable referenced before assignment"

# -- the hunks: (file, name, the stock text, its replacement)
HUNKS = [
    ("py/emitnative.c", "macros",
     "#define NEED_GLOBAL_EXC_HANDLER(emit) ((emit)->scope->exc_stack_size > 0 \\\n"
     "    || ((emit)->scope->scope_flags & (MP_SCOPE_FLAG_GENERATOR | MP_SCOPE_FLAG_REFGLOBALS)))\n",
     "#define NEED_GLOBAL_EXC_HANDLER(emit) ((emit)->scope->exc_stack_size > 0 \\\n"
     "    || ((emit)->scope->scope_flags & (MP_SCOPE_FLAG_GENERATOR | MP_SCOPE_FLAG_REFGLOBALS)))\n"
     "\n"
     "// %s (tools/patch_native_lines.py). A native function checks that a\n"
     "// local it reads is bound where it cannot prove it (NATIVE_BOUND), and a\n"
     "// non-generator one marks its frame and keeps a line table in its prelude\n"
     "// (NATIVE_LINES), from which mp_native_unwind (py/nativeglue.c) names its\n"
     "// line in an exception that leaves it.\n"
     "#if !MP_NATIVE_LINES || MICROPY_PERSISTENT_CODE_SAVE\n"
     "#define NATIVE_LINES_ARCH (0)\n"
     "#elif N_XTENSAWIN\n"
     "#define NATIVE_LINES_ARCH (1)\n"
     "#define NATIVE_REG_SP ASM_XTENSA_REG_A1\n"
     "#define NATIVE_LOCAL_SP_WORDS(emit, local) (ASM_NUM_REGS_SAVED + (local))\n"
     "#define NATIVE_BRANCH_IF_NONZERO(as, reg, dist) \\\n"
     "    asm_xtensa_op_bccz((as), ASM_XTENSA_CCZ_NE, (reg), (int32_t)(dist) - 4)\n"
     "#elif N_RV32\n"
     "#define NATIVE_LINES_ARCH (1)\n"
     "#define NATIVE_REG_SP ASM_RV32_REG_SP\n"
     "#define NATIVE_LOCAL_SP_WORDS(emit, local) ((emit)->as->locals_stack_offset / ASM_WORD_SIZE + (local))\n"
     "#define NATIVE_BRANCH_IF_NONZERO(as, reg, dist) \\\n"
     "    asm_rv32_opcode_bne((as), (reg), ASM_RV32_REG_ZERO, (mp_int_t)(dist))\n"
     "#elif N_X64\n"
     "#define NATIVE_LINES_ARCH (1)\n"
     "#define NATIVE_REG_SP ASM_X64_REG_RSP\n"
     "#define NATIVE_LOCAL_SP_WORDS(emit, local) (local)\n"
     "#define NATIVE_BRANCH_IF_NONZERO(as, reg, dist) native_x64_jnz_over((as), (reg), (dist))\n"
     "// test reg, reg; jnz to `dist` bytes past the test\n"
     "static void native_x64_jnz_over(asm_x64_t *as, int reg, size_t dist) {\n"
     "    size_t at = as->base.code_offset;\n"
     "    asm_x64_test_r64_with_r64(as, reg, reg);\n"
     "    uint8_t *c = mp_asm_base_get_cur_to_write_bytes(&as->base, 2);\n"
     "    if (c != NULL) {\n"
     "        c[0] = 0x75;\n"
     "        c[1] = (uint8_t)(at + dist - as->base.code_offset);\n"
     "    }\n"
     "}\n"
     "#else\n"
     "#define NATIVE_LINES_ARCH (0)\n"
     "#endif\n"
     "#if !NATIVE_LINES_ARCH\n"
     "#define NATIVE_REG_SP REG_TEMP0\n"
     "#define NATIVE_LOCAL_SP_WORDS(emit, local) (local)\n"
     "#define NATIVE_BRANCH_IF_NONZERO(as, reg, dist) (void)0\n"
     "#endif\n"
     "#define NATIVE_BOUND(emit) (NATIVE_LINES_ARCH && !(emit)->do_viper_types)\n"
     "#define NATIVE_LINES(emit) (NATIVE_BOUND(emit) \\\n"
     "    && !((emit)->scope->scope_flags & MP_SCOPE_FLAG_GENERATOR))\n"
     "#define MP_F_NATIVE_FRAME_ENTER_IDX (offsetof(mp_fun_table_t, native_frame_enter) / sizeof(uintptr_t))\n"
     "#define MP_F_NATIVE_UNBOUND_IDX (offsetof(mp_fun_table_t, native_unbound) / sizeof(uintptr_t))\n"
     "#define MP_F_NATIVE_GO_IDX (offsetof(mp_fun_table_t, native_go) / sizeof(uintptr_t))\n"
     "#define MP_F_NATIVE_LOOP_STOP_IDX (offsetof(mp_fun_table_t, native_loop_stop) / sizeof(uintptr_t))\n"
     % MARKER),
    ("py/emitnative.c", "emit_t",
     "    uint *label_slot;\n"
     "    uint exit_label;\n",
     "    uint *label_slot;\n"
     "    uint exit_label;\n"
     "    uint16_t mark_idx;        // NATIVE_LINES: the frame mark's local, just below code_state\n"
     "    mp_uint_t last_line;      // NATIVE_LINES: the line table's last line, and its code offset\n"
     "    size_t last_line_pos;\n"
     "    size_t lines_len;\n"
     "    size_t lines_alloc;\n"
     "    byte *lines;              // NATIVE_LINES: the line table, for the prelude\n"
     "    uint64_t bound;           // NATIVE_BOUND: the locals (below 64) bound on every path here\n"
     "    size_t label_bound_len;\n"
     "    uint64_t *label_bound;    // NATIVE_BOUND: per label, those bound on every jump to it\n"
     "    byte *label_loop;         // per label: NATIVE_LABEL_HERE, NATIVE_LABEL_LOOP\n"),
    ("py/emitnative.c", "new",
     "    mp_asm_base_init(&emit->as->base, max_num_labels);\n"
     "    return emit;\n",
     "    mp_asm_base_init(&emit->as->base, max_num_labels);\n"
     "    emit->label_bound_len = max_num_labels;\n"
     "    emit->label_bound = m_new(uint64_t, max_num_labels);\n"
     "    emit->label_loop = m_new0(byte, max_num_labels);\n"
     "    return emit;\n"),
    ("py/emitnative.c", "free",
     "    m_del(stack_info_t, emit->stack_info, emit->stack_info_alloc);\n",
     "    m_del(stack_info_t, emit->stack_info, emit->stack_info_alloc);\n"
     "    m_del(uint64_t, emit->label_bound, emit->label_bound_len);\n"
     "    m_del(byte, emit->label_loop, emit->label_bound_len);\n"
     "    m_del(byte, emit->lines, emit->lines_alloc);\n"),
    ("py/emitnative.c", "helpers",
     "static void emit_native_start_pass(emit_t *emit, pass_kind_t pass, scope_t *scope) {\n",
     "// A label passed in this pass, and one a jump goes back to: a loop's, known\n"
     "// from the function's first pass on.\n"
     "#define NATIVE_LABEL_HERE (1)\n"
     "#define NATIVE_LABEL_LOOP (2)\n"
     "\n"
     "// NATIVE_BOUND: a jump to `label` from here, and a label's own set\n"
     "static void native_bound_edge(emit_t *emit, mp_uint_t label) {\n"
     "    if (label < emit->label_bound_len) {\n"
     "        emit->label_bound[label] &= emit->bound;\n"
     "        if (emit->label_loop[label] & NATIVE_LABEL_HERE) {\n"
     "            emit->label_loop[label] |= NATIVE_LABEL_LOOP;\n"
     "        }\n"
     "    }\n"
     "}\n"
     "\n"
     "// A call of `idx`, which raises, unless `reg` is non-zero: its return\n"
     "// address names the line. The branch over the call is emitted with a\n"
     "// placeholder distance and written again once the call's size is known.\n"
     "static void native_call_unless(emit_t *emit, int reg, size_t idx) {\n"
     "    mp_asm_base_t *base = &emit->as->base;\n"
     "    size_t at = base->code_offset;\n"
     "    NATIVE_BRANCH_IF_NONZERO(emit->as, reg, 0);\n"
     "    ASM_CALL_IND(emit->as, idx);\n"
     "    size_t end = base->code_offset;\n"
     "    if (base->pass == MP_ASM_PASS_EMIT && end != at) {\n"
     "        base->code_offset = at;\n"
     "        NATIVE_BRANCH_IF_NONZERO(emit->as, reg, end - at);\n"
     "        base->code_offset = end;\n"
     "    }\n"
     "}\n"
     "\n"
     "static bool native_is_bound(emit_t *emit, mp_uint_t local_num) {\n"
     "    return local_num < 64 && ((emit->bound >> local_num) & 1);\n"
     "}\n"
     "\n"
     "// NATIVE_LINES: bytes and lines skipped, in the bytecode's line-info format\n"
     "// (py/emitbc.c, py/bc.h's mp_bytecode_get_source_line)\n"
     "static void native_line_byte(emit_t *emit, byte b) {\n"
     "    if (emit->lines_len == emit->lines_alloc) {\n"
     "        size_t new_alloc = emit->lines_alloc + 32;\n"
     "        emit->lines = m_renew(byte, emit->lines, emit->lines_alloc, new_alloc);\n"
     "        emit->lines_alloc = new_alloc;\n"
     "    }\n"
     "    emit->lines[emit->lines_len++] = b;\n"
     "}\n"
     "\n"
     "static void native_line_skip(emit_t *emit, mp_uint_t bytes_to_skip, mp_uint_t lines_to_skip) {\n"
     "    while (bytes_to_skip > 0 || lines_to_skip > 0) {\n"
     "        mp_uint_t b, l;\n"
     "        if (lines_to_skip <= 6 || bytes_to_skip > 0xf) {\n"
     "            b = MIN(bytes_to_skip, 0x1f);\n"
     "            l = b < bytes_to_skip ? 0 : MIN(lines_to_skip, 0x3);\n"
     "            native_line_byte(emit, b | (l << 5));\n"
     "        } else {\n"
     "            b = MIN(bytes_to_skip, 0xf);\n"
     "            l = MIN(lines_to_skip, 0x7ff);\n"
     "            native_line_byte(emit, 0x80 | b | ((l >> 4) & 0x70));\n"
     "            native_line_byte(emit, l);\n"
     "        }\n"
     "        bytes_to_skip -= b;\n"
     "        lines_to_skip -= l;\n"
     "    }\n"
     "}\n"
     "\n"
     "static void emit_native_start_pass(emit_t *emit, pass_kind_t pass, scope_t *scope) {\n"),
    ("py/emitnative.c", "start",
     "    // local variables begin unbound, and have unknown type\n",
     "    // Arguments, and the cells and free variables a closure keeps in its\n"
     "    // locals, are bound from the start; no label has a jump yet; the line\n"
     "    // table starts at line 1, offset 0, as bytecode's does.\n"
     "    emit->bound = 0;\n"
     "    for (mp_uint_t i = 0; i < num_args && i < 64; i++) {\n"
     "        emit->bound |= (uint64_t)1 << i;\n"
     "    }\n"
     "    for (mp_uint_t i = 0; i < scope->id_info_len; i++) {\n"
     "        id_info_t *id = &scope->id_info[i];\n"
     "        if ((id->kind == ID_INFO_KIND_CELL || id->kind == ID_INFO_KIND_FREE) && id->local_num < 64) {\n"
     "            emit->bound |= (uint64_t)1 << id->local_num;\n"
     "        }\n"
     "    }\n"
     "    for (size_t i = 0; i < emit->label_bound_len; i++) {\n"
     "        emit->label_bound[i] = ~(uint64_t)0;\n"
     "        emit->label_loop[i] = pass == MP_PASS_STACK_SIZE ? 0 : emit->label_loop[i] & NATIVE_LABEL_LOOP;\n"
     "    }\n"
     "    emit->lines_len = 0;\n"
     "    emit->last_line = 1;\n"
     "    emit->last_line_pos = 0;\n"
     "\n"
     "    // local variables begin unbound, and have unknown type\n"),
    ("py/emitnative.c", "mark slot",
     "        } else if (NEED_EXC_HANDLER_UNWIND(emit)) {\n"
     "            emit->code_state_start += 1;\n"
     "        }\n"
     "    }\n"
     "\n"
     "    size_t fun_table_off",
     "        } else if (NEED_EXC_HANDLER_UNWIND(emit)) {\n"
     "            emit->code_state_start += 1;\n"
     "        }\n"
     "    }\n"
     "    if (NATIVE_LINES(emit)) {\n"
     "        emit->mark_idx = emit->code_state_start;\n"
     "        emit->code_state_start += 1;  // for the frame mark, just below code_state\n"
     "    }\n"
     "\n"
     "    size_t fun_table_off"),
    ("py/emitnative.c", "enter",
     "            ASM_CALL_IND(emit->as, MP_F_SETUP_CODE_STATE);\n",
     "            // (NATIVE_LINES: the setup, then the frame mark)\n"
     "            ASM_CALL_IND(emit->as, NATIVE_LINES(emit) ? MP_F_NATIVE_FRAME_ENTER_IDX : MP_F_SETUP_CODE_STATE);\n"),
    ("py/emitnative.c", "prelude",
     "        emit->n_info = mp_asm_base_get_code_pos(&emit->as->base) - info_start;\n",
     "        if (NATIVE_LINES(emit)) {\n"
     "            // the frame mark's local and its stack-pointer offset in words, the\n"
     "            // machine code's length, then the line table (mp_native_unwind)\n"
     "            mp_encode_uint(&emit->as->base, mp_asm_base_get_cur_to_write_bytes, emit->mark_idx);\n"
     "            mp_encode_uint(&emit->as->base, mp_asm_base_get_cur_to_write_bytes,\n"
     "                NATIVE_LOCAL_SP_WORDS(emit, emit->mark_idx));\n"
     "            mp_encode_uint(&emit->as->base, mp_asm_base_get_cur_to_write_bytes, emit->prelude_offset);\n"
     "            for (size_t i = 0; i < emit->lines_len; i++) {\n"
     "                mp_asm_base_data(&emit->as->base, 1, emit->lines[i]);\n"
     "            }\n"
     "        }\n"
     "        emit->n_info = mp_asm_base_get_code_pos(&emit->as->base) - info_start;\n"),
    ("py/emitnative.c", "set_source_line",
     "static void emit_native_set_source_line(emit_t *emit, mp_uint_t source_line) {\n"
     "    (void)emit;\n"
     "    (void)source_line;\n"
     "}\n",
     "static void emit_native_set_source_line(emit_t *emit, mp_uint_t source_line) {\n"
     "    // the line table records where the line rises, as bytecode's does\n"
     "    if (NATIVE_LINES(emit) && source_line > emit->last_line) {\n"
     "        size_t pos = mp_asm_base_get_code_pos(&emit->as->base);\n"
     "        native_line_skip(emit, pos - emit->last_line_pos, source_line - emit->last_line);\n"
     "        emit->last_line_pos = pos;\n"
     "        emit->last_line = source_line;\n"
     "    }\n"
     "}\n"),
    ("py/emitnative.c", "push_exc_stack",
     "    e->is_active = true;\n",
     "    e->is_active = true;\n"
     "    native_bound_edge(emit, label);  // the handler is entered from anywhere after here\n"),
    ("py/emitnative.c", "label_assign",
     "static void emit_native_label_assign(emit_t *emit, mp_uint_t l) {\n"
     "    DEBUG_printf(\"label_assign(\" UINT_FMT \")\\n\", l);\n",
     "static void emit_native_label_assign(emit_t *emit, mp_uint_t l) {\n"
     "    DEBUG_printf(\"label_assign(\" UINT_FMT \")\\n\", l);\n"
     "    // A label reached only by jumps back to it is a loop's, entered past the\n"
     "    // code just before it, and a local stays bound once stored.\n"
     "    if (l < emit->label_bound_len) {\n"
     "        emit->bound &= emit->label_bound[l];\n"
     "        emit->label_loop[l] |= NATIVE_LABEL_HERE;\n"
     "    }\n"),
    ("py/emitnative.c", "label_assign loop",
     "    mp_asm_base_label_assign(&emit->as->base, l);\n"
     "    emit_post(emit);\n",
     "    mp_asm_base_label_assign(&emit->as->base, l);\n"
     "    if (NATIVE_BOUND(emit) && l < emit->label_bound_len && (emit->label_loop[l] & NATIVE_LABEL_LOOP)) {\n"
     "        // each turn of a loop: on, unless the console has it stopped\n"
     "        ASM_LOAD_REG_REG_OFFSET(emit->as, REG_TEMP0, REG_FUN_TABLE, MP_F_NATIVE_GO_IDX);\n"
     "        ASM_LOAD_REG_REG_OFFSET(emit->as, REG_TEMP0, REG_TEMP0, 0);\n"
     "        native_call_unless(emit, REG_TEMP0, MP_F_NATIVE_LOOP_STOP_IDX);\n"
     "    }\n"
     "    emit_post(emit);\n"),
    ("py/emitnative.c", "exit",
     "static void emit_native_global_exc_exit(emit_t *emit) {\n"
     "    // Label for end of function\n"
     "    emit_native_label_assign(emit, emit->exit_label);\n",
     "static void emit_native_global_exc_exit(emit_t *emit) {\n"
     "    // Label for end of function\n"
     "    emit_native_label_assign(emit, emit->exit_label);\n"
     "\n"
     "    if (NATIVE_LINES(emit)) {\n"
     "        // the frame mark, overwritten: this frame is gone\n"
     "        ASM_MOV_LOCAL_REG(emit->as, emit->mark_idx, NATIVE_REG_SP);\n"
     "    }\n"),
    ("py/emitnative.c", "load_fast",
     "static void emit_native_load_fast(emit_t *emit, qstr qst, mp_uint_t local_num) {\n",
     "// NATIVE_BOUND: the local read into `reg` is NULL, never bound: raise the\n"
     "// bytecode's NameError from a call here.\n"
     "static void emit_native_check_bound(emit_t *emit, int reg) {\n"
     "    native_call_unless(emit, reg, MP_F_NATIVE_UNBOUND_IDX);\n"
     "}\n"
     "\n"
     "static void emit_native_load_fast(emit_t *emit, qstr qst, mp_uint_t local_num) {\n"),
    ("py/emitnative.c", "load_fast body",
     "    emit_native_pre(emit);\n"
     "    if (local_num < MAX_REGS_FOR_LOCAL_VARS && CAN_USE_REGS_FOR_LOCALS(emit)) {\n"
     "        emit_post_push_reg(emit, vtype, reg_local_table[local_num]);\n"
     "    } else {\n"
     "        need_reg_single(emit, REG_TEMP0, 0);\n"
     "        emit_native_mov_reg_state(emit, REG_TEMP0, LOCAL_IDX_LOCAL_VAR(emit, local_num));\n"
     "        emit_post_push_reg(emit, vtype, REG_TEMP0);\n"
     "    }\n",
     "    emit_native_pre(emit);\n"
     "    bool check = NATIVE_BOUND(emit) && !native_is_bound(emit, local_num);\n"
     "    if (local_num < MAX_REGS_FOR_LOCAL_VARS && CAN_USE_REGS_FOR_LOCALS(emit)) {\n"
     "        if (check) {\n"
     "            emit_native_check_bound(emit, reg_local_table[local_num]);\n"
     "        }\n"
     "        emit_post_push_reg(emit, vtype, reg_local_table[local_num]);\n"
     "    } else {\n"
     "        need_reg_single(emit, REG_TEMP0, 0);\n"
     "        emit_native_mov_reg_state(emit, REG_TEMP0, LOCAL_IDX_LOCAL_VAR(emit, local_num));\n"
     "        if (check) {\n"
     "            emit_native_check_bound(emit, REG_TEMP0);\n"
     "        }\n"
     "        emit_post_push_reg(emit, vtype, REG_TEMP0);\n"
     "    }\n"),
    ("py/emitnative.c", "load_deref",
     "    ASM_LOAD_REG_REG_OFFSET(emit->as, REG_RET, reg_base, 1);\n"
     "    // closed over vars are always Python objects\n",
     "    ASM_LOAD_REG_REG_OFFSET(emit->as, REG_RET, reg_base, 1);\n"
     "    if (NATIVE_BOUND(emit)) {\n"
     "        emit_native_check_bound(emit, REG_RET);  // a cell's content may be unbound\n"
     "    }\n"
     "    // closed over vars are always Python objects\n"),
    ("py/emitnative.c", "store_fast",
     "static void emit_native_store_fast(emit_t *emit, qstr qst, mp_uint_t local_num) {\n"
     "    vtype_kind_t vtype;\n",
     "static void emit_native_store_fast(emit_t *emit, qstr qst, mp_uint_t local_num) {\n"
     "    vtype_kind_t vtype;\n"
     "    if (local_num < 64) {\n"
     "        emit->bound |= (uint64_t)1 << local_num;\n"
     "    }\n"),
    ("py/emitnative.c", "jump",
     "static void emit_native_jump(emit_t *emit, mp_uint_t label) {\n"
     "    DEBUG_printf(\"jump(label=\" UINT_FMT \")\\n\", label);\n",
     "static void emit_native_jump(emit_t *emit, mp_uint_t label) {\n"
     "    DEBUG_printf(\"jump(label=\" UINT_FMT \")\\n\", label);\n"
     "    native_bound_edge(emit, label);\n"),
    ("py/emitnative.c", "jump_helper",
     "static void emit_native_jump_helper(emit_t *emit, bool cond, mp_uint_t label, bool pop) {\n",
     "static void emit_native_jump_helper(emit_t *emit, bool cond, mp_uint_t label, bool pop) {\n"
     "    native_bound_edge(emit, label);\n"),
    ("py/emitnative.c", "unwind_jump",
     "static void emit_native_unwind_jump(emit_t *emit, mp_uint_t label, mp_uint_t except_depth) {\n",
     "static void emit_native_unwind_jump(emit_t *emit, mp_uint_t label, mp_uint_t except_depth) {\n"
     "    native_bound_edge(emit, label & ~MP_EMIT_BREAK_FROM_FOR);\n"),
    ("py/emitnative.c", "async_with",
     "static void emit_native_async_with_setup_finally(emit_t *emit, mp_uint_t label_aexit_no_exc, "
     "mp_uint_t label_finally_block, mp_uint_t label_ret_unwind_jump) {\n",
     "static void emit_native_async_with_setup_finally(emit_t *emit, mp_uint_t label_aexit_no_exc, "
     "mp_uint_t label_finally_block, mp_uint_t label_ret_unwind_jump) {\n"
     "    native_bound_edge(emit, label_aexit_no_exc);\n"
     "    native_bound_edge(emit, label_finally_block);\n"
     "    native_bound_edge(emit, label_ret_unwind_jump);\n"),
    ("py/emitnative.c", "for_iter",
     "static void emit_native_for_iter(emit_t *emit, mp_uint_t label) {\n",
     "static void emit_native_for_iter(emit_t *emit, mp_uint_t label) {\n"
     "    native_bound_edge(emit, label);\n"),
    ("py/nlr.h", "hook",
     "    top->ret_val = val; \\\n"
     "    nlr_call_jump_callbacks(top); \\\n",
     "    top->ret_val = val; \\\n"
     "    MP_NATIVE_UNWIND(val, top); \\\n"
     "    nlr_call_jump_callbacks(top); \\\n"),
    ("py/nlr.h", "declare",
     "#define MP_NLR_JUMP_HEAD(val, top) \\\n",
     "// %s (tools/patch_native_lines.py): the native frames a jump\n"
     "// leaves, and the one whose handler it reaches, name their lines in its\n"
     "// exception before it jumps (py/nativeglue.c).\n"
     "#if MICROPY_EMIT_NATIVE && !MICROPY_DYNAMIC_COMPILER && MICROPY_ENABLE_SOURCE_LINE \\\n"
     "    && (defined(__x86_64__) || (defined(__riscv) && __riscv_xlen == 32) \\\n"
     "    || (defined(__XTENSA_WINDOWED_ABI__) && defined(ESP_PLATFORM)))\n"
     "#define MP_NATIVE_LINES (1)\n"
     "void mp_native_unwind(void *val, nlr_buf_t *top);\n"
     "#define MP_NATIVE_UNWIND(val, top) mp_native_unwind((val), (top))\n"
     "#else\n"
     "#define MP_NATIVE_LINES (0)\n"
     "#define MP_NATIVE_UNWIND(val, top) (void)0\n"
     "#endif\n"
     "\n"
     "#define MP_NLR_JUMP_HEAD(val, top) \\\n" % MARKER),
    ("py/nativeglue.h", "table",
     "    const mp_obj_fun_builtin_var_t *stream_write_obj;\n"
     "} mp_fun_table_t;\n",
     "    const mp_obj_fun_builtin_var_t *stream_write_obj;\n"
     "    // %s: last, so no index above moves\n"
     "    void (*native_frame_enter)(mp_code_state_native_t *code_state, size_t n_args, size_t n_kw, const mp_obj_t *args);\n"
     "    void (*native_unbound)(void);\n"
     "    volatile uintptr_t *native_go;\n"
     "    void (*native_loop_stop)(void);\n"
     "} mp_fun_table_t;\n" % MARKER),
    ("py/nativeglue.c", "include",
     "#include \"py/nativeglue.h\"\n",
     "#include \"py/nativeglue.h\"\n"
     "#include \"py/objfun.h\"\n"),
    ("py/nativeglue.c", "functions",
     "const mp_fun_table_t mp_fun_table = {\n",
     "// %s (tools/patch_native_lines.py).\n"
     "\n"
     "// A frame mark is the mark slot's own address XOR one of these: a live\n"
     "// frame's, or one already named as the handler's of the exception a jump\n"
     "// carries. Its exit overwrites it with the stack pointer.\n"
     "#define NATIVE_MARK_LIVE ((uintptr_t)0xa5c3d2e1)\n"
     "#define NATIVE_MARK_NAMED ((uintptr_t)0x5a3c2d1e)\n"
     "\n"
     "// A native function's entry: the arguments in, then the word below its\n"
     "// code_state marks its frame. A failed argument check leaves no mark, so\n"
     "// that frame gets no traceback entry, as a bytecode frame gets none.\n"
     "static void mp_native_frame_enter(mp_code_state_native_t *code_state, size_t n_args, size_t n_kw, const mp_obj_t *args) {\n"
     "    uintptr_t *mark = (uintptr_t *)code_state - 1;\n"
     "    *mark = 0;\n"
     "    mp_setup_code_state_native(code_state, n_args, n_kw, args);\n"
     "    *mark = (uintptr_t)mark ^ NATIVE_MARK_LIVE;\n"
     "}\n"
     "\n"
     "// A native function read a local never bound, from the call at the read.\n"
     "static MP_NORETURN void mp_native_unbound(void) {\n"
     "    mp_raise_msg(&mp_type_NameError, MP_ERROR_TEXT(\"%s\"));\n"
     "}\n"
     "\n"
     "// 0 while whoever scheduled an exception wants every native loop's next turn\n"
     "// to take it, as bytecode's jumps take one always; anything else lets them on.\n"
     "volatile uintptr_t mp_native_go = 1;\n"
     "\n"
     "static void mp_native_loop_stop(void) {\n"
     "    mp_handle_pending(MP_HANDLE_PENDING_CALLBACKS_AND_EXCEPTIONS);\n"
     "}\n"
     "\n"
     "#if MP_NATIVE_LINES\n"
     "#if defined(__XTENSA_WINDOWED_ABI__)\n"
     "#include \"esp_debug_helpers.h\"\n"
     "#endif\n"
     "\n"
     "// The return address of the call the frame whose stack pointer is `sp` is\n"
     "// in, while nlr_jump runs and that call's callee is still on the stack.\n"
     "static uintptr_t native_frame_ra(uintptr_t sp) {\n"
     "    #if defined(__XTENSA_WINDOWED_ABI__)\n"
     "    // The register-window chain, spilled: each frame's base save area, just\n"
     "    // below its callee's stack pointer, holds its return address and its\n"
     "    // stack pointer (esp_backtrace_get_next_frame's walk).\n"
     "    uint32_t pc, at, next;\n"
     "    esp_backtrace_get_start(&pc, &at, &next);\n"
     "    for (int i = 0; i < 64 && at < sp; i++) {\n"
     "        uint32_t up = *(uint32_t *)(at - 12);\n"
     "        uint32_t up_next = *(uint32_t *)(at - 16);\n"
     "        if (up <= at) {\n"
     "            return 0;\n"
     "        }\n"
     "        pc = next;\n"
     "        next = up_next;\n"
     "        at = up;\n"
     "    }\n"
     "    return at == sp ? pc : 0;\n"
     "    #else\n"
     "    // x86-64: the call pushed it just below; RV32: the callee saved it in\n"
     "    // its frame's top word (GCC's frame layout).\n"
     "    return ((uintptr_t *)sp)[-1];\n"
     "    #endif\n"
     "}\n"
     "\n"
     "// The traceback entry of the marked frame `mark`, whose function is `fun`;\n"
     "// whether it is `top`'s owner, the frame whose handler the jump reaches.\n"
     "// An owner already `named` in this exception (a finally's re-raise, a\n"
     "// `raise` in its except) is not named again, as bytecode's END_FINALLY\n"
     "// and RAISE_LAST are not.\n"
     "static bool native_frame_trace(void *exc, const mp_obj_fun_bc_t *fun, uintptr_t *mark, nlr_buf_t *top, bool named) {\n"
     "    const byte *ip = mp_obj_fun_native_get_prelude_ptr(fun);\n"
     "    MP_BC_PRELUDE_SIG_DECODE(ip);\n"
     "    MP_BC_PRELUDE_SIZE_DECODE(ip);\n"
     "    (void)n_state;\n"
     "    (void)n_exc_stack;\n"
     "    (void)scope_flags;\n"
     "    (void)n_def_pos_args;\n"
     "    (void)n_cell;\n"
     "    const byte *info_top = ip + n_info;\n"
     "    qstr block = mp_decode_uint_value(ip);\n"
     "    for (size_t i = 0; i < 1 + n_pos_args + n_kwonly_args; i++) {\n"
     "        ip = mp_decode_uint_skip(ip);\n"
     "    }\n"
     "    size_t mark_idx = mp_decode_uint(&ip);\n"
     "    size_t mark_sp = mp_decode_uint(&ip);\n"
     "    size_t code_len = mp_decode_uint(&ip);\n"
     "    bool owner = mark - mark_idx == (uintptr_t *)top;\n"
     "    if (exc == NULL || (mark > (uintptr_t *)top && !owner)) {\n"
     "        return owner;\n"
     "    }\n"
     "    uintptr_t code = (uintptr_t)fun->bytecode;\n"
     "    uintptr_t ra = native_frame_ra((uintptr_t)(mark - mark_sp));\n"
     "    #if defined(__XTENSA_WINDOWED_ABI__)\n"
     "    ra = (ra & 0x3fffffff) | (code & 0xc0000000);  // the window bits off\n"
     "    #endif\n"
     "    if (ra <= code || ra > code + code_len) {\n"
     "        return owner;\n"
     "    }\n"
     "    #if defined(__riscv)\n"
     "    if ((*(const uint16_t *)(ra - 2) & 0xf07f) != 0x9002) {\n"
     "        return owner;  // not after the emitter's call (c.jalr): no line\n"
     "    }\n"
     "    #endif\n"
     "    #if MICROPY_EMIT_BYTECODE_USES_QSTR_TABLE\n"
     "    block = fun->context->constants.qstr_table[block];\n"
     "    qstr file = fun->context->constants.qstr_table[0];\n"
     "    #else\n"
     "    qstr file = fun->context->constants.source_file;\n"
     "    #endif\n"
     "    if (named) {\n"
     "        size_t n, *tb;\n"
     "        mp_obj_exception_get_traceback(MP_OBJ_FROM_PTR(exc), &n, &tb);\n"
     "        if (n >= 3 && tb[n - 3] == file && tb[n - 1] == block) {\n"
     "            return owner;\n"
     "        }\n"
     "    }\n"
     "    size_t line = mp_bytecode_get_source_line(ip, info_top, ra - 1 - code);\n"
     "    mp_obj_exception_add_traceback(MP_OBJ_FROM_PTR(exc), file, line, block);\n"
     "    return owner;\n"
     "}\n"
     "\n"
     "// From nlr_jump, before it jumps to `top`: the stack from here up to the\n"
     "// words just past `top` holds every native frame the jump leaves (below\n"
     "// `top`) and, when `top` is a native frame's own, that frame (its mark at\n"
     "// its local index above `top`). Each is named in the exception, innermost\n"
     "// first; a left frame's mark is cleared, the owner's marked named so its\n"
     "// own re-raise does not name it again.\n"
     "void mp_native_unwind(void *val, nlr_buf_t *top) {\n"
     "    volatile uintptr_t here = 0;\n"
     "    uintptr_t *p = (uintptr_t *)&here;\n"
     "    uintptr_t *end = (uintptr_t *)top + sizeof(nlr_buf_t) / sizeof(uintptr_t) + 3;\n"
     "    void *exc = val;\n"
     "    // NULL: the VM abort's jump (nlr_jump_abort), which no traceback takes.\n"
     "    if (val == NULL || val == &mp_const_GeneratorExit_obj\n"
     "        || !mp_obj_is_exception_instance(MP_OBJ_FROM_PTR(val))) {\n"
     "        exc = NULL;\n"
     "    }\n"
     "    for (; p < end; p++) {\n"
     "        uintptr_t m = *p;\n"
     "        bool live = m == ((uintptr_t)p ^ NATIVE_MARK_LIVE);\n"
     "        if (!live && m != ((uintptr_t)p ^ NATIVE_MARK_NAMED)) {\n"
     "            continue;\n"
     "        }\n"
     "        const mp_obj_fun_bc_t *fun = (const mp_obj_fun_bc_t *)p[1];\n"
     "        if (fun == NULL || fun->base.type != &mp_type_fun_native) {\n"
     "            continue;\n"
     "        }\n"
     "        if (p < (uintptr_t *)top) {\n"
     "            *p = 0;\n"
     "            if (live) {\n"
     "                native_frame_trace(exc, fun, p, top, false);\n"
     "            }\n"
     "        } else if (native_frame_trace(exc, fun, p, top, !live)) {\n"
     "            *p = (uintptr_t)p ^ NATIVE_MARK_NAMED;\n"
     "        }\n"
     "    }\n"
     "}\n"
     "#endif\n"
     "\n"
     "const mp_fun_table_t mp_fun_table = {\n" % (MARKER, _MSG)),
    ("py/nativeglue.c", "entries",
     "    &mp_stream_write_obj,\n"
     "};\n"
     "\n"
     "#elif",
     "    &mp_stream_write_obj,\n"
     "    mp_native_frame_enter,\n"
     "    mp_native_unbound,\n"
     "    &mp_native_go,\n"
     "    mp_native_loop_stop,\n"
     "};\n"
     "\n"
     "#elif"),
]


def _stock(mpy_dir, rel):
    """The checkout's own copy of `rel`, from its HEAD."""
    r = subprocess.run(["git", "-C", mpy_dir, "show", "HEAD:" + rel],
                       capture_output=True, text=True)
    if r.returncode != 0:
        sys.exit("!! native lines patch: cannot read the checkout's own %s (%s)"
                 % (rel, r.stderr.strip()))
    return r.stdout


def apply(mpy_dir):
    """Patch the checkout under `mpy_dir`; returns "patched", "already", or
    raises SystemExit naming the hunk that did not match exactly once. The
    files are made from the checkout's own copies (HEAD), so a tree carrying
    any other version of this patch is brought to this one."""
    paths = sorted({f for f, _, _, _ in HUNKS} | set(OLD_FILES))
    want = {rel: _stock(mpy_dir, rel) for rel in paths}
    for rel, name, old, new in HUNKS:
        n = want[rel].count(old)
        if n != 1:
            sys.exit("!! native lines patch did not apply -- %s hunk %r matches %d "
                     "times (the stock lines changed shape); nothing written"
                     % (rel, name, n))
        want[rel] = want[rel].replace(old, new)
    have = {}
    for rel in paths:
        with open(os.path.join(mpy_dir, rel), encoding="utf-8") as fh:
            have[rel] = fh.read()
    if have == want:
        return "already"
    for rel in paths:
        if have[rel] != want[rel]:
            with open(os.path.join(mpy_dir, rel), "w", encoding="utf-8") as fh:
                fh.write(want[rel])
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
