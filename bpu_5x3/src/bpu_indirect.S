// bpu_indirect.S — BPU-W03 workload for BPU-M003 (INDIRECT_TARGET_SUBSTITUTE).
//
// Target: a non-call non-return indirect branch `br x9` with X9 = GOOD.
// The SimpleIndirectPredictor installs GOOD on the first (mispredicted)
// execution, then hits with raw target = GOOD. Injection substitutes the
// output copy GOOD -> ALT once; the actual branch still resolves X9 = GOOD.
//
// Correct path (GOOD) signature: 0xb301. ALT (wrong path) signature: 0xb201.
//
// Build: gcc -nostdlib -static -o bpu_indirect bpu_indirect.S

        .text
        .global _start
        .type _start, %function
_start:
        ldr     x10, [sp]              // argc
        ldr     x11, [sp, #16]         // argv[1]
        ldrb    w12, [x11, #2]          // digit of "C0X"
        sub     w12, w12, #'0'

        cmp     w12, #1
        b.eq    b003_c01
        cmp     w12, #2
        b.eq    b003_c02
        cmp     w12, #3
        b.eq    b003_c03
        cmp     w12, #4
        b.eq    b003_c04
        cmp     w12, #5
        b.eq    b003_c05
        mov     x9, #0xdead
        b       b003_done

b003_c01:
        adr     x9, b003_good          // X9 = GOOD (actual target)
        mov     x4, #128               // iterations
        mov     x5, #0                 // result
b003_c01_loop:
b003_target:
        br      x9                     // indirect branch, X9 = GOOD
        mov     x5, #0xb301            // (fall-through: unreachable for BR)
        b       b003_c01_next

b003_good:
        mov     x5, #0xb301            // correct path (GOOD)
        b       b003_c01_next

b003_alt:
        mov     x5, #0xb201            // wrong path (ALT, squashed)
        b       b003_c01_next

b003_c01_next:
        subs    x4, x4, #1
        b.ne    b003_c01_loop
        b       b003_done

b003_c02:   // Activation Variation: ALT aligned across a 64B line
        adr     x9, b003_c02_good
        mov     x4, #128
        mov     x5, #0
b003_c02_loop:
b003_c02_target:
        br      x9
        mov     x5, #0xb302
        b       b003_c02_next
b003_c02_good:
        mov     x5, #0xb302
        b       b003_c02_next
        .balign 64
b003_c02_alt:
        mov     x5, #0xb202            // ALT (wrong, squashed)
        b       b003_c02_next
b003_c02_next:
        subs    x4, x4, #1
        b.ne    b003_c02_loop
        b       b003_done

b003_c03:   // Limited Dependency: single-instruction ALT block
        adr     x9, b003_c03_good
        mov     x4, #128
        mov     x5, #0
b003_c03_loop:
b003_c03_target:
        br      x9
        mov     x5, #0xb303
        b       b003_c03_next
b003_c03_good:
        mov     x5, #0xb303
        b       b003_c03_next
b003_c03_alt:
        mov     x5, #0xb203            // single-instruction ALT
b003_c03_next:
        subs    x4, x4, #1
        b.ne    b003_c03_loop
        b       b003_done

b003_c04:   // Extended Dependency: long ALT block (10 instr)
        adr     x9, b003_c04_good
        mov     x4, #128
        mov     x5, #0
b003_c04_loop:
b003_c04_target:
        br      x9
        mov     x5, #0xb304
        b       b003_c04_next
b003_c04_good:
        mov     x5, #0xb304
        b       b003_c04_next
b003_c04_alt:
        mov     x5, #0xb204            // long ALT chain
        add     x10, x10, #1
        add     x10, x10, #1
        add     x10, x10, #1
        add     x10, x10, #1
        add     x10, x10, #1
        add     x10, x10, #1
        add     x10, x10, #1
        add     x10, x10, #1
        add     x10, x10, #1
        add     x10, x10, #1
        b       b003_c04_next
b003_c04_next:
        subs    x4, x4, #1
        b.ne    b003_c04_loop
        b       b003_done

b003_c05_target:
        br      x9                     // <== target (INDIRECT_TARGET_SUBSTITUTE)
        mov     x5, #0xb305
        b       b003_c05_ret
b003_c05_alt:
        mov     x5, #0xb205            // ALT (wrong, squashed)
        b       b003_c05_ret
b003_c05_ret:
        ret
b003_c05_good:
        mov     x5, #0xb305
        b       b003_c05_ret

b003_c05:   // Control & Speculation: 8 outer BTB-miss redirects precede 8 target BR
        adr     x9, b003_c05_good         // X9 = GOOD
        mov     x5, #0                 // result accumulator
b003_c05_outer0:
        bl      b003_c05_target         // outer 0 (BTB miss)
        nop
b003_c05_after0:
b003_c05_outer1:
        bl      b003_c05_target         // outer 1 (BTB miss)
        nop
b003_c05_after1:
b003_c05_outer2:
        bl      b003_c05_target         // outer 2 (BTB miss)
        nop
b003_c05_after2:
b003_c05_outer3:
        bl      b003_c05_target         // outer 3 (BTB miss)
        nop
b003_c05_after3:
b003_c05_outer4:
        bl      b003_c05_target         // outer 4 (BTB miss)
        nop
b003_c05_after4:
b003_c05_outer5:
        bl      b003_c05_target         // outer 5 (BTB miss)
        nop
b003_c05_after5:
b003_c05_outer6:
        bl      b003_c05_target         // outer 6 (BTB miss)
        nop
b003_c05_after6:
b003_c05_outer7:
        bl      b003_c05_target         // outer 7 (BTB miss)
        nop
b003_c05_after7:
        b       b003_done

b003_done:
        mov     x9, x5                 // result = x5
        adrp    x10, res_buf
        add     x10, x10, :lo12:res_buf
        lsr     w12, w9, #12
        bl      hexdigit
        strb    w13, [x10, #9]
        lsr     w12, w9, #8
        and     w12, w12, #0xf
        bl      hexdigit
        strb    w13, [x10, #10]
        lsr     w12, w9, #4
        and     w12, w12, #0xf
        bl      hexdigit
        strb    w13, [x10, #11]
        and     w12, w9, #0xf
        bl      hexdigit
        strb    w13, [x10, #12]
        mov     x0, #1
        mov     x1, x10
        mov     x2, #14
        mov     x8, #64
        svc     #0
        mov     x0, #0
        mov     x8, #93
        svc     #0

hexdigit:
        cmp     w12, #10
        b.lo    1f
        add     w13, w12, #('a'-10)
        ret
1:
        add     w13, w12, #'0'
        ret

        .section .data
        .balign 8
res_buf:
        .ascii  "RESULT=0x0000\n"
