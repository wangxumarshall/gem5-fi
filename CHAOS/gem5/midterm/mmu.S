// ARM FS probe. The image, a single L1 translation table and two adjacent
// test words are entirely inside simulated RAM. No disk or guest OS.
.global _start
.text
_start:
    msr daifset, #15
    mov x0, #0xff
    msr mair_el3, x0
    ldr x0, =0x80803519
    msr tcr_el3, x0
    adr x0, table
    msr ttbr0_el3, x0
    dsb sy
    isb
    tlbi alle3
    dsb sy
    isb
    mrs x0, sctlr_el3
    orr x0, x0, #1
    msr sctlr_el3, x0
    isb
    adr x2, words
    ldr x3, [x2]
    dsb sy
    mov x0, #0
    cmp x3, #17
    b.eq normal
    cmp x3, #34
    b.ne unexpected
    mov x1, #34
    .inst 0xff220110
normal:
    .inst 0xff210110
unexpected:
    mov x1, #99
    .inst 0xff220110
    b .
    .ltorg
.balign 4096
table:
    .quad 0, 0, 0x80000701
    .space 4096-24
words:
    .quad 17, 34
