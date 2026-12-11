// idu_ldp_wb.S — IDU-W03 workload for IDU-M003 (LDP_WB_UOP_IMM_PLUS8).
//
// Target: A64 64-bit post-index LDP X10,X11,[X9],#d. The fault adds +8 to the
// writeback MicroAddXiUop immediate: X9_after = X9_before + d + 8. The load
// pair (MicroLdPair) is unchanged. Oracle = DELTA = X9_after - X9_before.
//
//   C01 Baseline Activation    d=16,  data 0x1101/0x2201
//   C02 Activation Variation   d=32,  data 0x1102/0x2202
//   C03 Limited Dependency     d=-16, X9 rebuilt before use (masked)
//   C04 Extended Dependency    d=64,  X9 consumed by address arithmetic
//   C05 Control & Speculation  d=-32, LDP on taken branch path

        .text
        .global _start
        .type _start, %function
_start:
        ldr     x10, [sp]
        ldr     x11, [sp, #16]
        ldrb    w12, [x11, #2]
        sub     w12, w12, #'0'
        cmp     w12, #1
        b.eq    m003_c01
        cmp     w12, #2
        b.eq    m003_c02
        cmp     w12, #3
        b.eq    m003_c03
        cmp     w12, #4
        b.eq    m003_c04
        cmp     w12, #5
        b.eq    m003_c05
        mov     x5, #0xdead
        b       m003_print

// C01 — Baseline Activation: d=16, delta consumed.
m003_c01:
        mov     x19, #0            // Oracle accumulator
        mov     x4, #5
m003_c01_loop:
        adrp    x9, data_c01
        add     x9, x9, :lo12:data_c01
        mov     x14, x9                 // X9_before
m003_target_c01:
        ldp     x10, x11, [x9], #16     // TARGET post-index LDP
        sub     x5, x9, x14             // DELTA = X9_after - X9_before
        add     x19, x19, x5      // accumulate per-iteration oracle
        sub     x4, x4, #1
        cbnz    x4, m003_c01_loop
        mov     x5, x19
        b       m003_print

// C02 — Activation Variation: d=32.
m003_c02:
        mov     x19, #0            // Oracle accumulator
        mov     x4, #5
m003_c02_loop:
        adrp    x9, data_c02
        add     x9, x9, :lo12:data_c02
        mov     x14, x9
m003_target_c02:
        ldp     x10, x11, [x9], #32     // TARGET
        sub     x5, x9, x14
        add     x19, x19, x5      // accumulate per-iteration oracle
        sub     x4, x4, #1
        cbnz    x4, m003_c02_loop
        mov     x5, x19
        b       m003_print

// C03 — Limited Dependency: d=-16, X9 rebuilt before use.
m003_c03:
        mov     x19, #0            // Oracle accumulator
        mov     x4, #5
m003_c03_loop:
        adrp    x9, data_c03
        add     x9, x9, :lo12:data_c03
        mov     x14, x9
m003_target_c03:
        ldp     x10, x11, [x9], #-16    // TARGET
        mov     x9, x14                 // rebuild correct X9 (overwrite)
        sub     x5, x9, x14             // DELTA = 0 (masked)
        add     x19, x19, x5      // accumulate per-iteration oracle
        sub     x4, x4, #1
        cbnz    x4, m003_c03_loop
        mov     x5, x19
        b       m003_print

// C04 — Extended Dependency: d=64, X9 consumed by address arithmetic.
m003_c04:
        mov     x19, #0            // Oracle accumulator
        mov     x4, #5
m003_c04_loop:
        adrp    x9, data_c04
        add     x9, x9, :lo12:data_c04
        mov     x14, x9
m003_target_c04:
        ldp     x10, x11, [x9], #64     // TARGET
        sub     x15, x9, x14            // consumer 1 (delta)
        add     x16, x15, x15           // consumer 2
        add     x5, x16, #1             // RESULT = 2*delta + 1
        add     x19, x19, x5      // accumulate per-iteration oracle
        sub     x4, x4, #1
        cbnz    x4, m003_c04_loop
        mov     x5, x19
        b       m003_print

// C05 — Control & Speculation: d=-32, LDP on taken branch path.
m003_c05:
        mov     x19, #0            // Oracle accumulator
        mov     x4, #5
m003_c05_loop:
        adrp    x9, data_c05
        add     x9, x9, :lo12:data_c05
        mov     x14, x9
        mov     x15, #1
        cmp     x15, #1                 // always taken
        b.ne    m003_c05_skip
m003_target_c05:
        ldp     x10, x11, [x9], #-32    // TARGET
        sub     x5, x9, x14
        b       m003_c05_next
m003_c05_skip:
        mov     x5, #0xbad
m003_c05_next:
        add     x19, x19, x5      // accumulate per-iteration oracle
        sub     x4, x4, #1
        cbnz    x4, m003_c05_loop
        mov     x5, x19
        b       m003_print

// print RESULT = 0x<16 hex> in x5, then exit(result & 0xff)
m003_print:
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
m003_hexloop:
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
        cbnz    x6, m003_hexloop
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

        .section .data
        .balign 16
data_c01: .quad 0x1101, 0x2201
data_c02: .quad 0x1102, 0x2202
data_c03: .quad 0x1103, 0x2203
data_c04: .quad 0x1104, 0x2204
data_c05: .quad 0x1105, 0x2205

        .section .bss
        .balign 8
outbuf:
        .skip 64