/* SPDX-License-Identifier: GPL-3.0-or-later
 * From pcsx-esp32's main/cpu0_stack.S, Copyright (C) 2026 Midworld Kim.
 *
 * The PS1's registers with the memory the RV32 recompiler takes on both
 * sides of them (rv32rec.h, RV32REC_SLOTS and RV32REC_KNOWN_AT), which the
 * core's own firmware lays out in main/cpu0_stack.S: generated code runs with
 * sp RV32REC_SLOTS below psxRegs, pushes into RV32REC_LOW bytes under that,
 * and reads two words of the GTE's past the registers. Left to the linker,
 * its neighbours would be what it writes over. The recompiler checks the
 * words' place as it starts. */
    .equ LOW,   512                 /* RV32REC_LOW */
    .equ SLOTS, 64                  /* RV32REC_SLOTS */
    .equ KNOWN, 880                 /* RV32REC_KNOWN_BOARD */

    .section .bss.ps1_regs, "aw", @nobits
    .balign 64
    .space LOW + SLOTS
    .global psxRegs
    .type psxRegs, @object
psxRegs:
    .space KNOWN
    .size psxRegs, KNOWN
    .global rv32rec_gte_known
    .type rv32rec_gte_known, @object
rv32rec_gte_known:
    .space 4
    .size rv32rec_gte_known, 4
    .global rv32rec_gte_unr
    .type rv32rec_gte_unr, @object
rv32rec_gte_unr:
    .space 4
    .size rv32rec_gte_unr, 4

/* The configuration of the vector unit, which the checks of the core's vector
   passes compare (.pcsx's pie/pie_cfg.h). */
    .text
    .globl pie_cfg_read
    .type pie_cfg_read, @function
pie_cfg_read:
    esp.movx.r.cfg a0
    ret
    .globl pie_cfg_write
    .type pie_cfg_write, @function
pie_cfg_write:
    esp.movx.w.cfg a0
    ret
