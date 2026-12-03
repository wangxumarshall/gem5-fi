ENTRY(_start)
SECTIONS {
 . = 0x00400000;
 .text : { *(.text.start) *(.text) *(.rodata*) }
 . = 0x00600000;
 .target : { *(.text.target) }
 . = 0x10000000;
 .data : { *(.data*) }
 .bss (NOLOAD) : { *(.bss*) *(COMMON) }
 /DISCARD/ : { *(.comment) *(.note*) }
}
