// Independent bare-metal ARM FS demo workload for MMU M08 (address
// translation fault). Same translation setup as midterm/mmu.S, but the loaded
// word is used in a computation (word * 3 + 5) and the result is printed to
// the PL011 UART as "MMU_DEMO_RESULT=0x00000000000000xx\n". There is no
// self-check / m5_fail: the host comparator verifies the printed value.
//   normal:  17 * 3 + 5 = 56   (0x38)
//   fault:   34 * 3 + 5 = 107  (0x6b)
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
    ldr x3, [x2]              // translated load: 17 normal, 34 when PA corrupted
    mov x4, #3
    mul x3, x3, x4            // * 3
    add x3, x3, #5            // + 5
    // print the 16 hex digits of x3 to the PL011 UART (0x1C090000)
    mov x6, #0x1c090000
    mov x7, #16
    mov x4, #60
hexloop:
    lsr x5, x3, x4
    and x5, x5, #15
    cmp x5, #10
    b.lt digit
    add x5, x5, #87
    b putc
digit:
    add x5, x5, #48
putc:
    ldr w8, [x6, #24]         // UARTFR
    tst w8, #0x20             // TXFF
    b.ne putc
    strb w5, [x6]             // UARTDR
    subs x4, x4, #4
    b.ge hexloop
    mov x5, #10
nl:
    ldr w8, [x6, #24]
    tst w8, #0x20
    b.ne nl
    strb w5, [x6]
    mov x0, #0
    .inst 0xff210110          // m5_exit 0
    b .
    .ltorg
.balign 4096
table:
    .quad 0x00000701, 0, 0x80000701   // 1GiB identity blocks for 0x0 and 0x80000000
    .space 4096-24
words:
    .quad 17, 34
