// idu_add_leaf.S — IDU-W01 workload for IDU-M001 (ADD_LEAF_TO_SUB).
//
// Target: ADR X10,X11,X12  == A64 word 0x8b0c016a (sf=1,S=0, LSL#0).
// Each context loops the target N=5 times (5 dynamic eligible decode events),
// then prints RESULT=<64-bit hex> and exits with (RESULT & 0xff).
//
// Contexts (frozen 17_Context_5x5 / 5.25个样本执行矩阵):
//   C01 Baseline Activation    A=19, B=5, direct consumer +7
//   C02 Activation Variation   A=0x10000, B=1, short-dep prep
//   C03 Limited Dependency     wrong SUB result overwritten before consumer
//   C04 Extended Dependency    2-level consumer chain
//   C05 Control & Speculation  target on the taken branch (correct path)
//
// Build (native aarch64 host):
//   gcc -nostdlib -static -o idu_add_leaf idu_add_leaf.S

        .text
        .global _start
        .type _start, %function
_start:
        ldr     x10, [sp]               // argc
        ldr     x11, [sp, #16]          // argv[1]
        ldrb    w12, [x11, #2]          // ASCII digit of "C0X"
        sub     w12, w12, #'0'          // 1..5
        cmp     w12, #1
        b.eq    m001_c01
        cmp     w12, #2
        b.eq    m001_c02
        cmp     w12, #3
        b.eq    m001_c03
        cmp     w12, #4
        b.eq    m001_c04
        cmp     w12, #5
        b.eq    m001_c05
        mov     x5, #0xdead
        b       m001_print

// ============================================================
// C01 — Baseline Activation: A=19, B=5, consumer RESULT=(X10+7).
// ============================================================
m001_c01:
        mov     x19, #0            // Oracle accumulator
        mov     x4, #5                  // N = 5 eligible events
m001_c01_loop:
        mov     x11, #19                // A
        mov     x12, #5                 // B
m001_target_c01:
        add     x10, x11, x12           // TARGET 0x8b0c016a
        add     x5, x10, #7             // consumer +7
        add     x19, x19, x5      // accumulate per-iteration oracle
        sub     x4, x4, #1
        cbnz    x4, m001_c01_loop
        mov     x5, x19
        b       m001_print

// ============================================================
// C02 — Activation Variation: A=0x10000, B=1, short dependency prep.
// ============================================================
m001_c02:
        mov     x19, #0            // Oracle accumulator
        mov     x4, #5
m001_c02_loop:
        movz    x11, #1, lsl #16        // A = 0x10000
        mov     x13, #1                 // B built via a producer
        mov     x12, x13                // (short dep chain)
m001_target_c02:
        add     x10, x11, x12           // TARGET 0x8b0c016a
        add     x5, x10, #7             // consumer +7
        add     x19, x19, x5      // accumulate per-iteration oracle
        sub     x4, x4, #1
        cbnz    x4, m001_c02_loop
        mov     x5, x19
        b       m001_print

// ============================================================
// C03 — Limited Dependency: SUB result overwritten before any consumer.
// ============================================================
m001_c03:
        mov     x19, #0            // Oracle accumulator
        mov     x4, #5
m001_c03_loop:
        mov     x11, #19                // A
        mov     x12, #5                 // B
m001_target_c03:
        add     x10, x11, x12           // TARGET (fault -> SUB result in X10)
        mov     x10, #19                // correct overwrite (A+B=24 -> 19+5)
        add     x10, x10, x12           // rebuild correct A+B = 24
        add     x5, x10, #7             // consumer sees correct 31
        add     x19, x19, x5      // accumulate per-iteration oracle
        sub     x4, x4, #1
        cbnz    x4, m001_c03_loop
        mov     x5, x19
        b       m001_print

// ============================================================
// C04 — Extended Dependency: X10 -> c1 -> c2 -> RESULT.
// ============================================================
m001_c04:
        mov     x19, #0            // Oracle accumulator
        mov     x4, #5
m001_c04_loop:
        mov     x11, #19                // A
        mov     x12, #5                 // B
m001_target_c04:
        add     x10, x11, x12           // TARGET 0x8b0c016a
        add     x13, x10, #3            // consumer 1
        sub     x14, x13, #2            // consumer 2
        add     x15, x14, #6            // consumer 3
        add     x5, x15, #0             // RESULT
        add     x19, x19, x5      // accumulate per-iteration oracle
        sub     x4, x4, #1
        cbnz    x4, m001_c04_loop
        mov     x5, x19
        b       m001_print

// ============================================================
// C05 — Control & Speculation: target on the taken side of a branch.
// ============================================================
m001_c05:
        mov     x19, #0            // Oracle accumulator
        mov     x4, #5
m001_c05_loop:
        mov     x11, #19                // A
        mov     x12, #5                 // B
        cmp     x11, x12                // condition: A>B (taken)
        b.le    m001_c05_skip           // wrong path (not the target)
m001_target_c05:
        add     x10, x11, x12           // TARGET 0x8b0c016a (correct path)
        add     x5, x10, #7             // consumer +7
        b       m001_c05_next
m001_c05_skip:
        mov     x5, #0xbad
m001_c05_next:
        add     x19, x19, x5      // accumulate per-iteration oracle
        sub     x4, x4, #1
        cbnz    x4, m001_c05_loop
        mov     x5, x19
        b       m001_print

// ============================================================
// print RESULT=0x<16 hex> in x5, then exit(result & 0xff)
// ============================================================
m001_print:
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
        mov     x6, #16                 // 16 hex digits (msb first)
        mov     x8, #60                 // shift = 4*(16-1)
m001_hexloop:
        lsr     x9, x5, x8
        and     w9, w9, #0xf
        cmp     w9, #10
        add     w9, w9, #'0'
        b.lo    1f
        add     w9, w9, #7              // 'A'-'0'-10
1:
        strb    w9, [x1], #1
        sub     x8, x8, #4
        sub     x6, x6, #1
        cbnz    x6, m001_hexloop
        mov     w2, #'\n'
        strb    w2, [x1]
        mov     x0, #1                  // write(1, outbuf, 25)
        adrp    x1, outbuf
        add     x1, x1, :lo12:outbuf
        mov     x2, #25
        mov     x8, #64
        svc     #0
        mov     x0, x5                  // exit(result & 0xff)
        and     x0, x0, #0xff
        mov     x8, #93
        svc     #0
        b       .

        .section .bss
        .balign 8
outbuf:
        .skip 64