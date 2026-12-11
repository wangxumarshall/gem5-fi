// idu_serialize.S — IDU-W04 workload for IDU-M004
// (DECODE_FALSE_SERIALIZE_BEFORE).
//
// Target: ADD X10,X11,X12 (0x8b0c016a). The fault sets the target DynInst's
// temporary SerializeBefore right before Decode publishes it to Rename; Rename
// then waits for the older in-flight state to drain (extra serialization
// delay, NO data change). RESULT is identical in Fault vs Control.
//
//   C01 Baseline Activation    two older independent ADDs in flight
//   C02 Activation Variation   16-entry dependent integer chain in flight
//   C03 Limited Dependency     single older instruction, no consumer
//   C04 Extended Dependency    12 prep + 3 consumers after the target
//   C05 Control & Speculation  target on taken branch path

        .text
        .global _start
        .type _start, %function
_start:
        ldr     x10, [sp]
        ldr     x11, [sp, #16]
        ldrb    w12, [x11, #2]
        sub     w12, w12, #'0'
        cmp     w12, #1
        b.eq    m004_c01
        cmp     w12, #2
        b.eq    m004_c02
        cmp     w12, #3
        b.eq    m004_c03
        cmp     w12, #4
        b.eq    m004_c04
        cmp     w12, #5
        b.eq    m004_c05
        mov     x5, #0xdead
        b       m004_print

// C01 — Baseline Activation: two older independent ADDs.
m004_c01:
        mov     x19, #0            // Oracle accumulator
        mov     x24, #0            // cold-load iteration offset
        mov     x4, #5
m004_c01_loop:
        mov     x11, #10
        mov     x12, #20
        add     x0, x11, x12           // older in-flight 1
        add     x1, x0, #1             // older in-flight 2
        // Older in-flight chain: cold DRAM load + dependent ALU, placed
        // immediately before the target so Rename's SerializeStall must
        // actually wait for real older ROB state to drain.
        adrp    x20, coldbuf
        add     x20, x20, :lo12:coldbuf
        add     x20, x20, x24
        ldr     x22, [x20]
        add     x23, x22, #1
        add     x24, x24, #4096
m004_target_c01:
        add     x10, x11, x12           // TARGET 0x8b0c016a
        add     x5, x10, #7
        add     x19, x19, x5      // accumulate per-iteration oracle
        sub     x4, x4, #1
        cbnz    x4, m004_c01_loop
        mov     x5, x19
        b       m004_print

// C02 — Activation Variation: 16-entry dependent chain.
m004_c02:
        mov     x19, #0            // Oracle accumulator
        mov     x24, #0            // cold-load iteration offset
        mov     x4, #5
m004_c02_loop:
        mov     x11, #34
        mov     x12, #5
        mov     x0, #0
        mov     x3, #16
m004_c02_chain:
        add     x0, x0, #1             // dependent chain (ROB pressure)
        sub     x3, x3, #1
        cbnz    x3, m004_c02_chain
        // Older in-flight chain: cold DRAM load + dependent ALU, placed
        // immediately before the target so Rename's SerializeStall must
        // actually wait for real older ROB state to drain.
        adrp    x20, coldbuf
        add     x20, x20, :lo12:coldbuf
        add     x20, x20, x24
        ldr     x22, [x20]
        add     x23, x22, #1
        add     x24, x24, #4096
m004_target_c02:
        add     x10, x11, x12           // TARGET 0x8b0c016a
        add     x5, x10, #7
        add     x19, x19, x5      // accumulate per-iteration oracle
        sub     x4, x4, #1
        cbnz    x4, m004_c02_loop
        mov     x5, x19
        b       m004_print

// C03 — Limited Dependency: single older instruction, no consumer.
m004_c03:
        mov     x19, #0            // Oracle accumulator
        mov     x24, #0            // cold-load iteration offset
        mov     x4, #5
m004_c03_loop:
        mov     x11, #80
        mov     x12, #7
        add     x0, x11, #1            // single older in-flight
        // Older in-flight chain: cold DRAM load + dependent ALU, placed
        // immediately before the target so Rename's SerializeStall must
        // actually wait for real older ROB state to drain.
        adrp    x20, coldbuf
        add     x20, x20, :lo12:coldbuf
        add     x20, x20, x24
        ldr     x22, [x20]
        add     x23, x22, #1
        add     x24, x24, #4096
m004_target_c03:
        add     x10, x11, x12           // TARGET 0x8b0c016a
        add     x5, x10, #7
        add     x19, x19, x5      // accumulate per-iteration oracle
        sub     x4, x4, #1
        cbnz    x4, m004_c03_loop
        mov     x5, x19
        b       m004_print

// C04 — Extended Dependency: 12 prep + 3 consumers.
m004_c04:
        mov     x19, #0            // Oracle accumulator
        mov     x24, #0            // cold-load iteration offset
        mov     x4, #5
m004_c04_loop:
        mov     x11, #19
        mov     x12, #39
        mov     x0, #0
        mov     x3, #12
m004_c04_prep:
        add     x0, x0, #1             // 12 independent prep instrs
        sub     x3, x3, #1
        cbnz    x3, m004_c04_prep
        // Older in-flight chain: cold DRAM load + dependent ALU, placed
        // immediately before the target so Rename's SerializeStall must
        // actually wait for real older ROB state to drain.
        adrp    x20, coldbuf
        add     x20, x20, :lo12:coldbuf
        add     x20, x20, x24
        ldr     x22, [x20]
        add     x23, x22, #1
        add     x24, x24, #4096
m004_target_c04:
        add     x10, x11, x12           // TARGET 0x8b0c016a
        add     x13, x10, #1            // consumer 1
        add     x14, x13, #2            // consumer 2
        add     x5, x14, #4             // consumer 3 (+7 total)
        add     x19, x19, x5      // accumulate per-iteration oracle
        sub     x4, x4, #1
        cbnz    x4, m004_c04_loop
        mov     x5, x19
        b       m004_print

// C05 — Control & Speculation: target on taken branch path.
m004_c05:
        mov     x19, #0            // Oracle accumulator
        mov     x24, #0            // cold-load iteration offset
        mov     x4, #5
m004_c05_loop:
        mov     x11, #47
        mov     x12, #71
        add     x0, x11, x12           // older in-flight
        cmp     x11, x12
        b.ge    m004_c05_skip
        // Older in-flight chain: cold DRAM load + dependent ALU, placed
        // immediately before the target so Rename's SerializeStall must
        // actually wait for real older ROB state to drain.
        adrp    x20, coldbuf
        add     x20, x20, :lo12:coldbuf
        add     x20, x20, x24
        ldr     x22, [x20]
        add     x23, x22, #1
        add     x24, x24, #4096
m004_target_c05:
        add     x10, x11, x12           // TARGET 0x8b0c016a (correct path)
        add     x5, x10, #7
        b       m004_c05_next
m004_c05_skip:
        mov     x5, #0xbad
m004_c05_next:
        add     x19, x19, x5      // accumulate per-iteration oracle
        sub     x4, x4, #1
        cbnz    x4, m004_c05_loop
        mov     x5, x19
        b       m004_print

// print RESULT = 0x<16 hex> in x5, then exit(result & 0xff)
m004_print:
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
m004_hexloop:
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
        cbnz    x6, m004_hexloop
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
        .section .data
        .balign 4096
coldbuf:
        .skip 65536