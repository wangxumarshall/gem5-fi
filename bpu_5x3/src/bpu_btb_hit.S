// bpu_btb_hit.S — BPU-W01 workload for BPU-M001 (BTB_HIT_MASK_ONCE).
//
// AArch64 static bare assembly. Frozen structure:
//   - target direct unconditional branch  B  (label b001_target)
//   - GOOD target (b001_good) loads signature 0xb101
//   - fall-through (wrong path, only taken speculatively when the BTB hit is
//     masked) loads signature 0xb001 and converges — always squashed on the
//     normal recovery path.
//   - each dynamic execution of b001_target with a raw BTB hit is one
//     eligible event (the very first execution is a BTB miss and installs the
//     entry via the squash-time BTB update).
//
// Contexts C01..C05 select different target-layout / wrong-path-window
// variants. This file implements C01 (baseline activation).
//
// Build (native aarch64 host):
//   gcc -nostdlib -static -o bpu_btb_hit bpu_btb_hit.S

        .text
        .global _start
        .type _start, %function
_start:
        // ---- parse context index from argv[1] (single ASCII digit 1..5) ----
        ldr     x10, [sp]              // argc
        ldr     x11, [sp, #16]         // argv[1] pointer
        ldrb    w12, [x11, #2]          // digit of "C0X"
        sub     w12, w12, #'0'         // 1..5

        cmp     w12, #1
        b.eq    b001_c01
        cmp     w12, #2
        b.eq    b001_c02
        cmp     w12, #3
        b.eq    b001_c03
        cmp     w12, #4
        b.eq    b001_c04
        cmp     w12, #5
        b.eq    b001_c05
        mov     x9, #0xdead            // bad context -> distinctive signature
        b       b001_done

// ============================================================
// C01 — Baseline Activation: single pre-warmed direct unconditional B.
// ============================================================
b001_c01:
        mov     x4, #128               // loop iterations (first = BTB install)
        mov     x9, #0                 // result accumulator
b001_c01_loop:
        // ---- target direct unconditional branch (eligible event) ----
b001_target:
        b       b001_good              // GOOD target (raw BTB hit)
        mov     x9, #0xb001            // wrong-path signature (squashed)
        mov     x9, #0xb001
        b       b001_c01_next

b001_good:
        mov     x9, #0xb101            // correct-path signature
        b       b001_c01_next

b001_c01_next:
        subs    x4, x4, #1
        b.ne    b001_c01_loop
        b       b001_done

// ============================================================
// C02..C05 — implemented as structural variants of C01 (see 17_Context_5x5).
// ============================================================
b001_c02:   // Activation Variation: GOED target aligned across a 64B line
        mov     x4, #128
        mov     x9, #0
b001_c02_loop:
b001_c02_target:
        b       b001_c02_good
        mov     x9, #0xb002            // wrong path
        mov     x9, #0xb002
        b       b001_c02_next
        .balign 64
b001_c02_good:
        mov     x9, #0xb102            // correct path
        b       b001_c02_next
b001_c02_next:
        subs    x4, x4, #1
        b.ne    b001_c02_loop
        b       b001_done

b001_c03:   // Limited Dependency: single-instruction wrong-path window
        mov     x4, #128
        mov     x9, #0
b001_c03_loop:
b001_c03_target:
        b       b001_c03_good
        mov     x9, #0xb003            // single wrong-path instr (short window)
b001_c03_good:
        mov     x9, #0xb103            // correct path
        subs    x4, x4, #1
        b.ne    b001_c03_loop
        b       b001_done

b001_c04:   // Extended Dependency: long wrong-path window (12 instrs)
        mov     x4, #128
        mov     x9, #0
b001_c04_loop:
b001_c04_target:
        b       b001_c04_good
        mov     x9, #0xb004            // long wrong-path chain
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
        b       b001_c04_next
b001_c04_good:
        mov     x9, #0xb104            // correct path
        b       b001_c04_next
b001_c04_next:
        subs    x4, x4, #1
        b.ne    b001_c04_loop
        b       b001_done

b001_c05_target:
        b       b001_c05_good          // <== target branch (BTB_HIT_MASK_ONCE)
        mov     x9, #0xb005            // wrong path (squashed when masked)
        mov     x9, #0xb005
        b       b001_c05_ret
b001_c05_good:
        mov     x9, #0xb105            // correct path
b001_c05_ret:
        ret

b001_c05:   // Control & Speculation: outer BTB-miss redirects precede target events
        mov     x9, #0                 // result accumulator
b001_c05_outer0:
        bl      b001_c05_target         // outer 0 (BTB miss)
        nop
b001_c05_after0:
b001_c05_outer1:
        bl      b001_c05_target         // outer 1 (BTB miss)
        nop
b001_c05_after1:
b001_c05_outer2:
        bl      b001_c05_target         // outer 2 (BTB miss)
        nop
b001_c05_after2:
b001_c05_outer3:
        bl      b001_c05_target         // outer 3 (BTB miss)
        nop
b001_c05_after3:
b001_c05_outer4:
        bl      b001_c05_target         // outer 4 (BTB miss)
        nop
b001_c05_after4:
b001_c05_outer5:
        bl      b001_c05_target         // outer 5 (BTB miss)
        nop
b001_c05_after5:
b001_c05_outer6:
        bl      b001_c05_target         // outer 6 (BTB miss)
        nop
b001_c05_after6:
b001_c05_outer7:
        bl      b001_c05_target         // outer 7 (BTB miss)
        nop
b001_c05_after7:
b001_c05_outer8:
        bl      b001_c05_target         // outer 8 (BTB miss)
        nop
b001_c05_after8:
b001_c05_outer9:
        bl      b001_c05_target         // outer 9 (BTB miss)
        nop
b001_c05_after9:
b001_c05_outer10:
        bl      b001_c05_target         // outer 10 (BTB miss)
        nop
b001_c05_after10:
b001_c05_outer11:
        bl      b001_c05_target         // outer 11 (BTB miss)
        nop
b001_c05_after11:
b001_c05_outer12:
        bl      b001_c05_target         // outer 12 (BTB miss)
        nop
b001_c05_after12:
b001_c05_outer13:
        bl      b001_c05_target         // outer 13 (BTB miss)
        nop
b001_c05_after13:
b001_c05_outer14:
        bl      b001_c05_target         // outer 14 (BTB miss)
        nop
b001_c05_after14:
b001_c05_outer15:
        bl      b001_c05_target         // outer 15 (BTB miss)
        nop
b001_c05_after15:
        b       b001_done

b001_done:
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
        mov     x8, #64                 // __NR_write
        svc     #0

        mov     x0, #0
        mov     x8, #93                 // __NR_exit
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
        .ascii  "RESULT=0x0000\n"       // 14 bytes; digits patched at offset 9..12
        .size res_buf, 14
