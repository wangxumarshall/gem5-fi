// bpu_local_update.S — BPU-W05 workload for BPU-M005 (LOCALBP_DROP_THRESHOLD_UPDATE).
//
// A single static B.cond (label b005_target) is executed via bl/ret from a
// loop; its direction is controlled by the Z flag set before each bl. The
// LocalBP 2-bit counter (indexed by b005_target's PC) is driven through a
// deterministic sequence; each iteration produces threshold-crossing commit
// updates (old=1 taken, and old=2 not-taken on the re-arm) that are the M005
// eligible events. Injection drops one such update, so the next probe lookup
// reads a stale counter and the direction prediction differs, then recovers.
//
// Correct (taken) path signature: 0xb501. Wrong (not-taken) path: 0xb401.
//
// Build: gcc -nostdlib -static -o bpu_local_update bpu_local_update.S

        .text
        .global _start
        .type _start, %function
_start:
        ldr     x10, [sp]              // argc
        ldr     x11, [sp, #16]         // argv[1]
        ldrb    w12, [x11, #2]          // digit of "C0X"
        sub     w12, w12, #'0'

        cmp     w12, #1
        b.eq    b005_c01
        cmp     w12, #2
        b.eq    b005_c02
        cmp     w12, #3
        b.eq    b005_c03
        cmp     w12, #4
        b.eq    b005_c04
        cmp     w12, #5
        b.eq    b005_c05
        mov     x9, #0xdead
        b       b005_done

b005_c01:
        mov     x4, #64                // U->P iterations
        mov     x9, #0xb501
        mov     x5, #0                 // cmp base (0)
        mov     x6, #1                 // cmp other (1)

b005_loop:
        // ---- training: 8 not-taken (drive counter toward 0) ----
        mov     x7, #8
b005_train:
        cmp     x5, x6                 // Z=0 -> not-taken
        bl      b005_target
        subs    x7, x7, #1
        b.ne    b005_train

        // ---- T x1: taken (0 -> 1) ----
        cmp     x5, x5                 // Z=1 -> taken
        bl      b005_target

        // ---- U: taken (1 -> 2, threshold cross = eligible event) ----
        cmp     x5, x5                 // Z=1 -> taken
        bl      b005_target

        // ---- deterministic padding (1024 straight-line ADD, loop) ----
        mov     x7, #1024
b005_pad:
        add     x8, x8, #1
        subs    x7, x7, #1
        b.ne    b005_pad

        // ---- P: taken (probe lookup) ----
        cmp     x5, x5                 // Z=1 -> taken
        bl      b005_target

        subs    x4, x4, #1
        b.ne    b005_loop
        mov     x9, #0xb501
        b       b005_done

// ---- the single static target B.cond (LocalBP counter indexed by this PC) ----
b005_target:
        b.eq    b005_tpath
        mov     x9, #0xb401            // not-taken path
        b       b005_common_ret
b005_tpath:
        mov     x9, #0xb501            // taken path
b005_common_ret:
        ret

b005_c02:   // Activation Variation: opposite threshold (U=not-taken 2->1)
        mov     x4, #64
        mov     x9, #0xb502
        mov     x5, #0
        mov     x6, #1
b005_c02_loop:
        mov     x7, #8
b005_c02_train:
        cmp     x5, x5                 // taken (-> saturate 3)
        bl      b005_target
        subs    x7, x7, #1
        b.ne    b005_c02_train
        cmp     x5, x6                 // N x1 (3 -> 2)
        bl      b005_target
        cmp     x5, x6                 // U = not-taken (2 -> 1 crossing)
        bl      b005_target
        mov     x7, #1024
b005_c02_pad:
        add     x8, x8, #1
        subs    x7, x7, #1
        b.ne    b005_c02_pad
        cmp     x5, x6                 // P = not-taken (probe)
        bl      b005_target
        subs    x4, x4, #1
        b.ne    b005_c02_loop
        mov     x9, #0xb502
        b       b005_done

b005_c03:   // Limited Dependency: U immediately before P (no pad)
        mov     x4, #64
        mov     x9, #0xb503
        mov     x5, #0
        mov     x6, #1
b005_c03_loop:
        mov     x7, #8
b005_c03_train:
        cmp     x5, x6                 // not-taken (-> 0)
        bl      b005_target
        subs    x7, x7, #1
        b.ne    b005_c03_train
        cmp     x5, x5                 // T x1 (0 -> 1)
        bl      b005_target
        cmp     x5, x5                 // U = taken (1 -> 2 crossing)
        bl      b005_target
        cmp     x5, x5                 // P = taken (probe, no pad)
        bl      b005_target
        subs    x4, x4, #1
        b.ne    b005_c03_loop
        mov     x9, #0xb503
        b       b005_done

b005_c04:   // Extended Dependency: long pad (1280) + downstream branch
        mov     x4, #64
        mov     x9, #0xb504
        mov     x5, #0
        mov     x6, #1
b005_c04_loop:
        mov     x7, #8
b005_c04_train:
        cmp     x5, x6                 // not-taken (-> 0)
        bl      b005_target
        subs    x7, x7, #1
        b.ne    b005_c04_train
        cmp     x5, x5                 // T x1 (0 -> 1)
        bl      b005_target
        cmp     x5, x5                 // U = taken (1 -> 2 crossing)
        bl      b005_target
        mov     x7, #1280
b005_c04_pad:
        add     x8, x8, #1
        subs    x7, x7, #1
        b.ne    b005_c04_pad
        cmp     x5, x5                 // P = taken (probe)
        bl      b005_target
        cmp     x5, x5                 // downstream branch (depends on P state)
        bl      b005_target
        subs    x4, x4, #1
        b.ne    b005_c04_loop
        mov     x9, #0xb504
        b       b005_done

b005_c05_target:
        mov     x7, #8
b005_c05_train:
        cmp     x5, x6                 // not-taken (-> 0)
        bl      b005_target
        subs    x7, x7, #1
        b.ne    b005_c05_train
        cmp     x5, x5                 // T x1 (0 -> 1)
        bl      b005_target
        cmp     x5, x5                 // U = taken (1 -> 2 crossing)
        bl      b005_target
        mov     x7, #1024
b005_c05_pad:
        add     x8, x8, #1
        subs    x7, x7, #1
        b.ne    b005_c05_pad
        cmp     x5, x5                 // P = taken (probe)
        bl      b005_target
        mov     x9, #0xb505            // C05 signature (b005_target clobbers x9)
        b       b005_c05_dispatch

b005_c05_dispatch:
        cbz     x14, b005_c05_after0
        cmp     x14, #1
        b.eq    b005_c05_after1
        cmp     x14, #2
        b.eq    b005_c05_after2
        cmp     x14, #3
        b.eq    b005_c05_after3
        cmp     x14, #4
        b.eq    b005_c05_after4
        cmp     x14, #5
        b.eq    b005_c05_after5
        cmp     x14, #6
        b.eq    b005_c05_after6
        b       b005_c05_after7

b005_c05:   // Control & Speculation: 8 outer BTB-miss redirects precede 8 U/P sequences
        mov     x9, #0xb505
        mov     x5, #0
        mov     x6, #1
b005_c05_outer0:
        mov     x14, #0
        b       b005_c05_target
        nop
b005_c05_after0:
b005_c05_outer1:
        mov     x14, #1
        b       b005_c05_target
        nop
b005_c05_after1:
b005_c05_outer2:
        mov     x14, #2
        b       b005_c05_target
        nop
b005_c05_after2:
b005_c05_outer3:
        mov     x14, #3
        b       b005_c05_target
        nop
b005_c05_after3:
b005_c05_outer4:
        mov     x14, #4
        b       b005_c05_target
        nop
b005_c05_after4:
b005_c05_outer5:
        mov     x14, #5
        b       b005_c05_target
        nop
b005_c05_after5:
b005_c05_outer6:
        mov     x14, #6
        b       b005_c05_target
        nop
b005_c05_after6:
b005_c05_outer7:
        mov     x14, #7
        b       b005_c05_target
        nop
b005_c05_after7:
        b       b005_done

b005_done:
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
