/* The kernel runs where it is copied: just above the 64 KB that DOS programs can reach beyond 1 MB. */
OUTPUT_FORMAT("elf32-i386")
ENTRY(_start)
SECTIONS
{
    . = 0x110000;
    .text : { *(.head) *(.text .text.*) }
    .rodata : { *(.rodata .rodata.*) }
    .data : { *(.data .data.*) . = ALIGN(4); LONG(0) }     /* last word: checksum, set by tools/heart.py */
    _edata = .;
    .bss : { *(.bss .bss.* COMMON) . = ALIGN(4); }
    _end = .;
    /DISCARD/ : { *(.comment) *(.note*) *(.eh_frame*) }
}
