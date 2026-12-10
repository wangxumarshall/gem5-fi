// bpu_direction.S — BPU-W02 workload for BPU-M002 (COND_LOOKUP_BOOL_INVERT).
//
// Target: a conditional branch B.EQ that is ALWAYS taken (flags forced with
// `cmp x5, x5`). After warmup the TournamentBP direction prediction converges
// to taken (raw_dir == actual_dir). Injection inverts the direction bool once
// => predictor selects not-taken (fall-through) => wrong path => recovered.
//
// Correct path (taken) signature: 0xb201. Wrong path (fall-through): 0xb301.
//
// Build: gcc -nostdlib -static -o bpu_direction bpu_direction.S

        .text
        .global _start
        .type _start, %function
_start:
        ldr     x10, [sp]              // argc
        ldr     x11, [sp, #16]         // argv[1]
        ldrb    w12, [x11, #2]          // digit of "C0X"
        sub     w12, w12, #'0'

        cmp     w12, #1
        b.eq    b002_c01
        cmp     w12, #2
        b.eq    b002_c02
        cmp     w12, #3
        b.eq    b002_c03
        cmp     w12, #4
        b.eq    b002_c04
        cmp     w12, #5
        b.eq    b002_c05
        mov     x9, #0xdead
        b       b002_done

b002_c01:
        mov     x4, #128               // iterations
        mov     x9, #0
        mov     x5, #7                 // compare operand (equal -> Z=1)
b002_c01_loop:
        cmp     x5, x5                 // set Z=1 => B.EQ taken
b002_target:
        b.eq    b002_good              // conditional branch (taken)
        mov     x9, #0xb301            // wrong path (not-taken, squashed)
        mov     x9, #0xb301
        b       b002_c01_next

b002_good:
        mov     x9, #0xb201            // correct path (taken)
        b       b002_c01_next

b002_c01_next:
        subs    x4, x4, #1
        b.ne    b002_c01_loop
        b       b002_done

b002_c02:   // Activation Variation: MI (negative) taken — different cond code
        mov     x4, #128
        mov     x9, #0
        mov     x5, #0
        mov     x6, #1
b002_c02_loop:
        cmp     x5, x6                 // 0 - 1 = -1 -> N=1 -> MI taken
b002_c02_target:
        b.mi    b002_c02_good
        mov     x9, #0xb302            // wrong path (not-taken, squashed)
        mov     x9, #0xb302
        b       b002_c02_next
b002_c02_good:
        mov     x9, #0xb202            // correct path (taken)
        b       b002_c02_next
b002_c02_next:
        subs    x4, x4, #1
        b.ne    b002_c02_loop
        b       b002_done

b002_c03:   // Limited Dependency: single-instruction wrong-path window
        mov     x4, #128
        mov     x9, #0
        mov     x5, #7
b002_c03_loop:
        cmp     x5, x5                 // EQ taken
b002_c03_target:
        b.eq    b002_c03_good
        mov     x9, #0xb303            // single wrong-path instruction
b002_c03_good:
        mov     x9, #0xb203            // correct path
        subs    x4, x4, #1
        b.ne    b002_c03_loop
        b       b002_done

b002_c04:   // Extended Dependency: long wrong-path chain (10 instr)
        mov     x4, #128
        mov     x9, #0
        mov     x5, #7
b002_c04_loop:
        cmp     x5, x5                 // EQ taken
b002_c04_target:
        b.eq    b002_c04_good
        mov     x9, #0xb304            // long wrong-path chain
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
        b       b002_c04_next
b002_c04_good:
        mov     x9, #0xb204            // correct path
        b       b002_c04_next
b002_c04_next:
        subs    x4, x4, #1
        b.ne    b002_c04_loop
        b       b002_done

b002_c05_target:
        cmp     x5, x5                 // EQ taken
        b.eq    b002_c05_good
        mov     x9, #0xb305            // wrong path
        mov     x9, #0xb305
        b       b002_c05_ret
b002_c05_good:
        mov     x9, #0xb205            // correct path
b002_c05_ret:
        ret

b002_c05:   // Control & Speculation: 8 outer BTB-miss redirects precede 8 target events
        mov     x9, #0                 // result accumulator
        mov     x5, #7                 // target compare base (cmp x5,x5 -> taken)
b002_c05_outer0:
        bl      b002_c05_target         // outer 0 (BTB miss)
        nop
b002_c05_after0:
b002_c05_outer1:
        bl      b002_c05_target         // outer 1 (BTB miss)
        nop
b002_c05_after1:
b002_c05_outer2:
        bl      b002_c05_target         // outer 2 (BTB miss)
        nop
b002_c05_after2:
b002_c05_outer3:
        bl      b002_c05_target         // outer 3 (BTB miss)
        nop
b002_c05_after3:
b002_c05_outer4:
        bl      b002_c05_target         // outer 4 (BTB miss)
        nop
b002_c05_after4:
b002_c05_outer5:
        bl      b002_c05_target         // outer 5 (BTB miss)
        nop
b002_c05_after5:
b002_c05_outer6:
        bl      b002_c05_target         // outer 6 (BTB miss)
        nop
b002_c05_after6:
b002_c05_outer7:
        bl      b002_c05_target         // outer 7 (BTB miss)
        nop
b002_c05_after7:
b002_c05_outer8:
        bl      b002_c05_target         // outer 8 (BTB miss)
        nop
b002_c05_after8:
b002_c05_outer9:
        bl      b002_c05_target         // outer 9 (BTB miss)
        nop
b002_c05_after9:
b002_c05_outer10:
        bl      b002_c05_target         // outer 10 (BTB miss)
        nop
b002_c05_after10:
b002_c05_outer11:
        bl      b002_c05_target         // outer 11 (BTB miss)
        nop
b002_c05_after11:
b002_c05_outer12:
        bl      b002_c05_target         // outer 12 (BTB miss)
        nop
b002_c05_after12:
b002_c05_outer13:
        bl      b002_c05_target         // outer 13 (BTB miss)
        nop
b002_c05_after13:
b002_c05_outer14:
        bl      b002_c05_target         // outer 14 (BTB miss)
        nop
b002_c05_after14:
b002_c05_outer15:
        bl      b002_c05_target         // outer 15 (BTB miss)
        nop
b002_c05_after15:
b002_c05_outer16:
        bl      b002_c05_target         // outer 16 (BTB miss)
        nop
b002_c05_after16:
b002_c05_outer17:
        bl      b002_c05_target         // outer 17 (BTB miss)
        nop
b002_c05_after17:
b002_c05_outer18:
        bl      b002_c05_target         // outer 18 (BTB miss)
        nop
b002_c05_after18:
b002_c05_outer19:
        bl      b002_c05_target         // outer 19 (BTB miss)
        nop
b002_c05_after19:
b002_c05_outer20:
        bl      b002_c05_target         // outer 20 (BTB miss)
        nop
b002_c05_after20:
b002_c05_outer21:
        bl      b002_c05_target         // outer 21 (BTB miss)
        nop
b002_c05_after21:
b002_c05_outer22:
        bl      b002_c05_target         // outer 22 (BTB miss)
        nop
b002_c05_after22:
b002_c05_outer23:
        bl      b002_c05_target         // outer 23 (BTB miss)
        nop
b002_c05_after23:
        b       b002_done

b002_done:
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
