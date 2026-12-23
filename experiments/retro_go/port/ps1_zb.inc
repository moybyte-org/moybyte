/* The Zba and Zbb instructions of the core's polygon rows (.pcsx's
 * unai_poly_rows.S, unai_poly_gt.S) in base ones, for an ESP32-P4 before v3,
 * which has neither: macros of their names, which the assembler takes first.
 * None changes a register but rd. */
    .macro sh_add n, rd, a, b
    .ifc \rd, \b
    .ifc \rd, \a                    /* would need a register to spare */
    .error "shNadd of a register, itself and into itself"
    .endif
    .rept 1 << \n
    add     \rd, \rd, \a
    .endr
    .else
    slli    \rd, \a, \n
    add     \rd, \rd, \b
    .endif
    .endm
    .macro sh1add rd, a, b
    sh_add  1, \rd, \a, \b
    .endm
    .macro sh2add rd, a, b
    sh_add  2, \rd, \a, \b
    .endm

/* rd = a, or b where the branch does not hold for (a, b). */
    .macro pick op, rd, a, b
    .ifc \rd, \b
    \op     \rd, \a, .Lpick\@
    mv      \rd, \a
    .else
    .ifnc \rd, \a
    mv      \rd, \a
    .endif
    \op     \rd, \b, .Lpick\@
    mv      \rd, \b
    .endif
.Lpick\@:
    .endm
    .macro min rd, a, b
    pick    ble, \rd, \a, \b
    .endm
    .macro max rd, a, b
    pick    bge, \rd, \a, \b
    .endm
    .macro minu rd, a, b
    pick    bleu, \rd, \a, \b
    .endm
    .macro maxu rd, a, b
    pick    bgeu, \rd, \a, \b
    .endm

    .macro zext.h rd, a
    slli    \rd, \a, 16
    srli    \rd, \rd, 16
    .endm
    .macro sext.h rd, a
    slli    \rd, \a, 16
    srai    \rd, \rd, 16
    .endm
    .macro sext.b rd, a
    slli    \rd, \a, 24
    srai    \rd, \rd, 24
    .endm
