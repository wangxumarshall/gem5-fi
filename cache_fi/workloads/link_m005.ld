ENTRY(_start)
SECTIONS {
 . = 0x20000000;
 .text : { *(.text.start) *(.text) *(.rodata*) }
 . = 0x30000000;
 .data : { *(.data*) }
 .bss (NOLOAD) : { *(.bss*) *(COMMON) }
 /DISCARD/ : { *(.comment) *(.note*) }
}
