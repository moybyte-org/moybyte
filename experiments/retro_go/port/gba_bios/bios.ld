/* The GBA's BIOS: its vectors (core.s's .init) at 0, nothing it could write. */
SECTIONS {
  . = 0;
  .text : { *(.init) *(.text .text.*) *(.rodata .rodata.*) }
  .data : { *(.data .data.* .bss .bss.* COMMON) }
  /DISCARD/ : { *(.comment) *(.note*) *(.ARM.*) }
}
ASSERT(SIZEOF(.data) == 0, "a BIOS has no memory of its own")
ASSERT(SIZEOF(.text) <= 0x4000, "a BIOS is 16 KB")
