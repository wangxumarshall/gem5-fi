// idu_false_unknown.S — IDU-W05 workload for IDU-M005 (FALSE_UNKNOWN64_NOP).
//
// ARM FullSystem bare-metal EL1h guest. Boots at EL3 (reset), drops to EL1h,
// installs VBAR_EL1 + a sync vector table, then runs a main test with a legal
// A64 NOP (0xd503201f) as the target in an N=3 loop. The fault replaces the
// target NOP's private StaticInst with Unknown64 -> UndefinedInstruction ->
// precise sync trap into the currentEL.SP_ELx (0x200) vector; the handler
// records ESR_EL1/ELR_EL1, increments handler_count, does ELR+=4 and ERETs.
//
// Contexts differ by the prefix structure before the target NOP loop.
// Assembled at -Ttext-segment=0x80000000 (VExpress_GEM5_V1 reset vector).
// Build:  gcc -DC01 -nostdlib -static -Wl,-Ttext-segment=0x80000000 \
//            -o idu_false_unknown_C01 idu_false_unknown.S

        .section .text
        .global _start
_start:
        // ---- EL3 -> EL1h drop ----
        adrp x0, stack_top
        add  x0, x0, :lo12:stack_top
        msr  spsel, #1                  // SP_EL3
        mov  sp, x0
        mov  x0, #0x30                  // SCR_EL3 RES1
        orr  x0, x0, #(1 << 0)          // NS = 1 (non-secure EL1)
        orr  x0, x0, #(1 << 8)          // HCE = 1 (HCR_EL2 writable)
        orr  x0, x0, #(1 << 10)         // RW = 1 (EL1 AArch64)
        msr  scr_el3, x0
        mov  x0, #((1 << 8) | (1 << 12)) // CPTR_EL3: no SVE/SME trap
        msr  cptr_el3, x0
        mov  x0, #(1 << 31)             // HCR_EL2.RW = 1 (EL1 AArch64)
        msr  hcr_el2, x0
        isb
        mov  x0, #5                     // SPSR_EL3 = EL1h (M=0b00101)
        msr  spsr_el3, x0
        adr  x0, el1_entry
        msr  elr_el3, x0
        isb
        eret

el1_entry:
        adrp x0, stack_top
        add  x0, x0, :lo12:stack_top
        msr  spsel, #1                  // SP_EL1
        mov  sp, x0
        adrp x0, vector_table
        add  x0, x0, :lo12:vector_table
        msr  vbar_el1, x0
        isb
        // Keep DAIF masked: a synchronous UndefinedInstruction is not masked
        // by DAIF, and leaving IRQ/FIQ masked keeps the run deterministic
        // (no asynchronous exception can compete with the target trap).
        // reset counters
        adrp x1, count
        add  x1, x1, :lo12:count
        str  wzr, [x1]
        adrp x1, cont_count
        add  x1, x1, :lo12:cont_count
        str  wzr, [x1]
        adrp x1, esr_saved
        add  x1, x1, :lo12:esr_saved
        str  xzr, [x1]
        adrp x1, elr_saved
        add  x1, x1, :lo12:elr_saved
        str  xzr, [x1]
        adrp x1, spsr_saved
        add  x1, x1, :lo12:spsr_saved
        str  xzr, [x1]
        b    main_test

        .balign 2048
vector_table:
        b    sync_handler               // 0x000 sync currentEL SP_EL0
        .balign 0x80
        b    .                          // 0x080 irq
        .balign 0x80
        b    .                          // 0x100 fiq
        .balign 0x80
        b    .                          // 0x180 serror
        .balign 0x80
        b    sync_handler               // 0x200 sync currentEL SP_ELx
        .balign 0x80
        b    .                          // 0x280 irq
        .balign 0x80
        b    .                          // 0x300 fiq
        .balign 0x80
        b    .                          // 0x380 serror
        .balign 0x80
        b    .                          // 0x400 sync lower EL AArch64
        .balign 0x80
        b    .                          // 0x480
        .balign 0x80
        b    .                          // 0x500
        .balign 0x80
        b    .                          // 0x580
        .balign 0x80
        b    .                          // 0x600 sync lower EL AArch32
        .balign 0x80
        b    .                          // 0x680
        .balign 0x80
        b    .                          // 0x700
        .balign 0x80
        b    .                          // 0x780

// ---- synchronous handler (EL1h, catches UndefinedInstruction) ----
sync_handler:
        mrs  x0, esr_el1
        adrp x1, esr_saved
        add  x1, x1, :lo12:esr_saved
        str  x0, [x1]
        mrs  x0, elr_el1
        adrp x1, elr_saved
        add  x1, x1, :lo12:elr_saved
        str  x0, [x1]
        mrs  x0, spsr_el1
        adrp x1, spsr_saved
        add  x1, x1, :lo12:spsr_saved
        str  x0, [x1]
        // handler_count++
        adrp x1, count
        add  x1, x1, :lo12:count
        ldr  w2, [x1]
        add  w2, w2, #1
        str  w2, [x1]
        // ELR_EL1 += 4 (skip the faulted NOP) and ERET
        mrs  x0, elr_el1
        add  x0, x0, #4
        msr  elr_el1, x0
        isb
        eret

// ============================================================
// main_test — NOP in an N=3 loop. Prefix varies by context.
// ============================================================
main_test:
#ifdef C01
        mov  x10, #3
.Lm005_loop:
target_nop_c01:
        nop                             // 0xd503201f (target)
        adrp x1, cont_count
        add  x1, x1, :lo12:cont_count
        ldr  w2, [x1]
        add  w2, w2, #1
        str  w2, [x1]
        sub  x10, x10, #1
        cbnz x10, .Lm005_loop
#elif defined(C02)
        mov  x0, #0
        mov  x2, #8                     // 8-entry prefix chain
.Lm005_pre:
        add  x0, x0, #1
        sub  x2, x2, #1
        cbnz x2, .Lm005_pre
        mov  x10, #3
.Lm005_loop:
target_nop_c02:
        nop                             // 0xd503201f (target)
        adrp x1, cont_count
        add  x1, x1, :lo12:cont_count
        ldr  w2, [x1]
        add  w2, w2, #1
        str  w2, [x1]
        sub  x10, x10, #1
        cbnz x10, .Lm005_loop
#elif defined(C03)
        mov  x10, #3
.Lm005_loop:
        // write a RAM marker before the target (precise-boundary check)
        adrp x1, marker
        add  x1, x1, :lo12:marker
        mov  w2, #1
        str  w2, [x1]
target_nop_c03:
        nop                             // 0xd503201f (target)
        adrp x1, cont_count
        add  x1, x1, :lo12:cont_count
        ldr  w2, [x1]
        add  w2, w2, #1
        str  w2, [x1]
        sub  x10, x10, #1
        cbnz x10, .Lm005_loop
#elif defined(C04)
        mov  x0, #0
        mov  x2, #4                     // short prefix chain
.Lm005_pre:
        add  x0, x0, #1
        sub  x2, x2, #1
        cbnz x2, .Lm005_pre
        mov  x10, #3
.Lm005_loop:
target_nop_c04:
        nop                             // 0xd503201f (target)
        adrp x1, cont_count
        add  x1, x1, :lo12:cont_count
        ldr  w2, [x1]
        add  w2, w2, #1
        str  w2, [x1]
        sub  x10, x10, #1
        cbnz x10, .Lm005_loop
#elif defined(C05)
        mov  x10, #3
.Lm005_loop:
        mov  x2, #1
        cmp  x2, #1
        b.ne .Lm005_skip                // branch around the target
target_nop_c05:
        nop                             // 0xd503201f (target, taken path)
        adrp x1, cont_count
        add  x1, x1, :lo12:cont_count
        ldr  w2, [x1]
        add  w2, w2, #1
        str  w2, [x1]
.Lm005_skip:
        sub  x10, x10, #1
        cbnz x10, .Lm005_loop
#endif
        b    output_result

// ============================================================
// output_result — Guest Oracle over PL011 UART0 (0x1c090000).
// ============================================================
output_result:
        ldr  x0, =hdr
        bl   uart_puts
        ldr  x0, =hc
        bl   uart_puts
        adrp x1, count
        add  x1, x1, :lo12:count
        ldr  x0, [x1]
        bl   print_dec
        ldr  x0, =nl
        bl   uart_puts
        ldr  x0, =cc
        bl   uart_puts
        adrp x1, cont_count
        add  x1, x1, :lo12:cont_count
        ldr  x0, [x1]
        bl   print_dec
        ldr  x0, =nl
        bl   uart_puts
        ldr  x0, =esr
        bl   uart_puts
        adrp x1, esr_saved
        add  x1, x1, :lo12:esr_saved
        ldr  x0, [x1]
        bl   print_dec
        ldr  x0, =nl
        bl   uart_puts
        ldr  x0, =elr
        bl   uart_puts
        adrp x1, elr_saved
        add  x1, x1, :lo12:elr_saved
        ldr  x0, [x1]
        bl   print_dec
        ldr  x0, =nl
        bl   uart_puts
        ldr  x0, =spsr
        bl   uart_puts
        adrp x1, spsr_saved
        add  x1, x1, :lo12:spsr_saved
        ldr  x0, [x1]
        bl   print_dec
        ldr  x0, =nl
        bl   uart_puts
        ldr  x0, =end
        bl   uart_puts
        b    .Ldone

.Ldone:
        ldr  x1, =0x1c090000
1:      ldr  w2, [x1, #0x18]
        tst  w2, #(1 << 5)
        b.ne 1b
        mov  w2, #0x04
        str  w2, [x1]
        wfe
        b    .Ldone

// ---- UART helpers (PL011 UART0 @ 0x1c090000) ----
uart_putc:
        ldr  x1, =0x1c090000
1:      ldr  w2, [x1, #0x18]
        tst  w2, #(1 << 5)
        b.ne 1b
        str  w0, [x1]
        ret

uart_puts:
        stp  x29, x30, [sp, #-16]!
        mov  x29, sp
        mov  x3, x0
1:      ldrb w0, [x3], #1
        cbz  w0, 2f
        bl   uart_putc
        b    1b
2:      ldp  x29, x30, [sp], #16
        ret

print_dec:
        stp  x29, x30, [sp, #-16]!
        mov  x29, sp
        adrp x1, numbuf
        add  x1, x1, :lo12:numbuf
        add  x3, x1, #24
        mov  x4, x3
        mov  x6, x0
1:      mov  x7, #10
        udiv x8, x6, x7
        msub x9, x8, x7, x6
        add  w9, w9, #'0'
        strb w9, [x4, #-1]!
        mov  x6, x8
        cbnz x6, 1b
2:      ldrb w0, [x4], #1
        bl   uart_putc
        cmp  x4, x3
        b.lo 2b
        ldp  x29, x30, [sp], #16
        ret

        .section .rodata
hdr:    .asciz "IDU_M005_RESULT\n"
hc:     .asciz "handler_count="
cc:     .asciz "continuation_count="
esr:    .asciz "esr="
elr:    .asciz "elr="
spsr:   .asciz "spsr="
end:    .asciz "IDU_M005_END\n"
nl:     .asciz "\n"

        .section .bss
        .balign 8
count:      .skip 8
cont_count: .skip 8
marker:     .skip 8
esr_saved:  .skip 8
elr_saved:  .skip 8
spsr_saved: .skip 8
numbuf:     .skip 64
stack:      .skip 4096
stack_top: