// idu_src_desc.S — IDU-W02 workload for IDU-M002 (ARCH_SRC_RN_SUBSTITUTE).
//
// Target: ADD X10,X11,X12 (0x8b0c016a). The fault rewrites the private
// StaticInst's Rn source descriptor X11 -> X13. Rename then maps X13 normally.
// Each context loops the target N=5 times and prints RESULT=(dest + 7).
//
//   C01 Baseline Activation    X11=9, X12=5, X13=27 (direct consumer)
//   C02 Activation Variation   X13 via short dep (X11=31,X12=3,X13=66)
//   C03 Limited Dependency     wrong result overwritten before consumer
//   C04 Extended Dependency    X13=8, X11=41, X12=15, 2-level chain
//   C05 Control & Speculation  target on taken branch (X11=44,X12=12,X13=60)

        .text
        .global _start
        .type _start, %function
_start:
        ldr     x10, [sp]
        ldr     x11, [sp, #16]
        ldrb    w12, [x11, #2]
        sub     w12, w12, #'0'
        cmp     w12, #1
        b.eq    m002_c01
        cmp     w12, #2
        b.eq    m002_c02
        cmp     w12, #3
        b.eq    m002_c03
        cmp     w12, #4
        b.eq    m002_c04
        cmp     w12, #5
        b.eq    m002_c05
        mov     x5, #0xdead
        b       m002_print

// C01 — Baseline Activation
m002_c01:
        mov     x19, #0            // Oracle accumulator
        mov     x4, #5
m002_c01_loop:
        mov     x11, #9                 // X11 (real Rn)
        mov     x12, #5                 // Rm
        mov     x13, #27                // X13 (false Rn used by the fault)
m002_target_c01:
        add     x10, x11, x12           // TARGET 0x8b0c016a
        add     x5, x10, #7
        add     x19, x19, x5      // accumulate per-iteration oracle
        sub     x4, x4, #1
        cbnz    x4, m002_c01_loop
        mov     x5, x19
        b       m002_print

// C02 — Activation Variation: X13 produced by a short dependency.
m002_c02:
        mov     x19, #0            // Oracle accumulator
        mov     x4, #5
m002_c02_loop:
        mov     x11, #31
        mov     x12, #3
        mov     x14, #66
        mov     x13, x14                // X13 via producer
m002_target_c02:
        add     x10, x11, x12           // TARGET 0x8b0c016a
        add     x5, x10, #7
        add     x19, x19, x5      // accumulate per-iteration oracle
        sub     x4, x4, #1
        cbnz    x4, m002_c02_loop
        mov     x5, x19
        b       m002_print

// C03 — Limited Dependency: wrong dest overwritten before consumer.
m002_c03:
        mov     x19, #0            // Oracle accumulator
        mov     x4, #5
m002_c03_loop:
        mov     x11, #9
        mov     x12, #5
        mov     x13, #27
m002_target_c03:
        add     x10, x11, x12           // TARGET (fault -> X10 = X13+X12)
        mov     x10, x11                // overwrite with correct X11
        add     x10, x10, x12           // rebuild correct (X11+X12)
        add     x5, x10, #7
        add     x19, x19, x5      // accumulate per-iteration oracle
        sub     x4, x4, #1
        cbnz    x4, m002_c03_loop
        mov     x5, x19
        b       m002_print

// C04 — Extended Dependency: 2-level consumer chain.
m002_c04:
        mov     x19, #0            // Oracle accumulator
        mov     x4, #5
m002_c04_loop:
        mov     x11, #41
        mov     x12, #15
        mov     x13, #8
m002_target_c04:
        add     x10, x11, x12           // TARGET 0x8b0c016a
        add     x13, x10, #3
        sub     x14, x13, #2
        add     x5, x14, #6
        add     x19, x19, x5      // accumulate per-iteration oracle
        sub     x4, x4, #1
        cbnz    x4, m002_c04_loop
        mov     x5, x19
        b       m002_print

// C05 — Control & Speculation: target on the taken branch.
m002_c05:
        mov     x19, #0            // Oracle accumulator
        mov     x4, #5
m002_c05_loop:
        mov     x11, #44
        mov     x12, #12
        mov     x13, #60
        cmp     x11, x12
        b.le    m002_c05_skip
m002_target_c05:
        add     x10, x11, x12           // TARGET 0x8b0c016a (correct path)
        add     x5, x10, #7
        b       m002_c05_next
m002_c05_skip:
        mov     x5, #0xbad
m002_c05_next:
        add     x19, x19, x5      // accumulate per-iteration oracle
        sub     x4, x4, #1
        cbnz    x4, m002_c05_loop
        mov     x5, x19
        b       m002_print

// print RESULT = 0x<16 hex> in x5, then exit(result & 0xff)
m002_print:
        adrp    x1, outbuf
        add     x1, x1, :lo12:outbuf
        mov     w2, #'R'; strb w2, [x1], #1
        mov     w2, #'E'; strb w2, [x1], #1
        mov     w2, #'S'; strb w2, [x1], #1
        mov     w2, #'U'; strb w2, [x1], #1
        mov     w2, #'L'; strb w2, [x1], #1
        mov     w2, #'T'; strb w2, [x1], #1
        mov     w2, #'='; strb w2, [x1], #1
        mov     w2, #'0'; strb w2, [x1], #1
        mov     w2, #'x'; strb w2, [x1], #1
        mov     x6, #16
        mov     x8, #60
m002_hexloop:
        lsr     x9, x5, x8
        and     w9, w9, #0xf
        cmp     w9, #10
        add     w9, w9, #'0'
        b.lo    1f
        add     w9, w9, #7
1:
        strb    w9, [x1], #1
        sub     x8, x8, #4
        sub     x6, x6, #1
        cbnz    x6, m002_hexloop
        mov     w2, #'\n'
        strb    w2, [x1]
        mov     x0, #1
        adrp    x1, outbuf
        add     x1, x1, :lo12:outbuf
        mov     x2, #25
        mov     x8, #64
        svc     #0
        mov     x0, x5
        and     x0, x0, #0xff
        mov     x8, #93
        svc     #0
        b       .

        .section .bss
        .balign 8
outbuf:
        .skip 64