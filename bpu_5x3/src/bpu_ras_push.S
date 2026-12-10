// bpu_ras_push.S — BPU-W04 workload for BPU-M004 (RAS_PUSH_STORED_PC_SUBSTITUTE).
//
// Target: `bl b004_callee` (a call). RAS pushes the return address GOOD =
// (BL PC + 4). Injection substitutes the pushed PCState GOOD -> ALT once; the
// paired `ret` then predicts ALT while actual X30 = GOOD.
//
// Correct path (return to GOOD) signature: 0xb401. ALT path signature: 0xb501.
//
// Build: gcc -nostdlib -static -o bpu_ras_push bpu_ras_push.S

        .text
        .global _start
        .type _start, %function
_start:
        ldr     x10, [sp]              // argc
        ldr     x11, [sp, #16]         // argv[1]
        ldrb    w12, [x11, #2]          // digit of "C0X"
        sub     w12, w12, #'0'

        cmp     w12, #1
        b.eq    b004_c01
        cmp     w12, #2
        b.eq    b004_c02
        cmp     w12, #3
        b.eq    b004_c03
        cmp     w12, #4
        b.eq    b004_c04
        cmp     w12, #5
        b.eq    b004_c05
        mov     x9, #0xdead
        b       b004_done

b004_c01:
        mov     x4, #128               // iterations
        mov     x9, #0
b004_c01_loop:
b004_target:
        bl      b004_callee            // RAS push GOOD = (b004_target + 4)
        mov     x9, #0xb401            // return point (GOOD): correct path
        b       b004_c01_next

b004_callee:
        ret                             // pop RAS -> predict return (GOOD/ALT)
b004_alt:
        mov     x9, #0xb501            // ALT path (wrong, squashed)
        b       b004_c01_next

b004_c01_next:
        subs    x4, x4, #1
        b.ne    b004_c01_loop
        b       b004_done

b004_c02:   // Activation Variation: target BL with one nested inner call
        mov     x4, #128
        mov     x9, #0
b004_c02_loop:
b004_c02_target:
        bl      b004_c02_outer         // target BL (push GOOD, faulted->ALT)
        mov     x9, #0xb402            // return point (GOOD): correct
        b       b004_c02_next
b004_c02_outer:
        stp     x30, xzr, [sp, #-16]!  // save caller X30 (=GOOD)
        bl      b004_c02_inner         // inner BL (normal)
        ldp     x30, xzr, [sp], #16    // restore X30 (=GOOD)
        ret                            // target RET: consumes the faulted entry
b004_c02_inner:
        ret                            // inner RET (normal)
b004_c02_alt:
        mov     x9, #0xb502            // ALT path (wrong, squashed)
        b       b004_c02_next
b004_c02_next:
        subs    x4, x4, #1
        b.ne    b004_c02_loop
        b       b004_done

b004_c03:   // Limited Dependency: push written, RET never reached (no pop)
        mov     x4, #12                // small loop: 12 pushes keep RAS under 16
        mov     x9, #0
b004_c03_loop:
b004_c03_target:
        bl      b004_c03_callee        // target BL (push GOOD, faulted->ALT)
        mov     x9, #0xb403            // (return point skipped by callee)
b004_c03_callee:
        b       b004_c03_after         // return WITHOUT `ret` -> no RAS pop
b004_c03_after:
        mov     x9, #0xb403            // correct signature
        subs    x4, x4, #1
        b.ne    b004_c03_loop
        b       b004_done

b004_c04:   // Extended Dependency: two nested inner calls before target RET
        mov     x4, #128
        mov     x9, #0
b004_c04_loop:
b004_c04_target:
        bl      b004_c04_outer         // target BL (push GOOD, faulted->ALT)
        mov     x9, #0xb404            // return point (GOOD): correct
        b       b004_c04_next
b004_c04_outer:
        stp     x30, xzr, [sp, #-16]!
        bl      b004_c04_mid           // mid BL (normal)
        ldp     x30, xzr, [sp], #16
        ret                            // target RET: consumes faulted entry
b004_c04_mid:
        stp     x30, xzr, [sp, #-16]!
        bl      b004_c04_inner         // inner BL (normal)
        ldp     x30, xzr, [sp], #16
        ret
b004_c04_inner:
        ret
b004_c04_alt:
        mov     x9, #0xb504            // ALT path (wrong, squashed)
        b       b004_c04_next
b004_c04_next:
        subs    x4, x4, #1
        b.ne    b004_c04_loop
        b       b004_done

b004_c05_target:
        bl      b004_c05_callee        // target BL (push GOOD, faulted->ALT)
        mov     x9, #0xb405            // return point (GOOD): correct
        b       b004_c05_dispatch
b004_c05_callee:
        ret
b004_c05_alt:
        mov     x9, #0xb505            // ALT path (wrong, squashed)
        b       b004_c05_dispatch

b004_c05_dispatch:
        cbz     x14, b004_c05_after0
        cmp     x14, #1
        b.eq    b004_c05_after1
        cmp     x14, #2
        b.eq    b004_c05_after2
        cmp     x14, #3
        b.eq    b004_c05_after3
        cmp     x14, #4
        b.eq    b004_c05_after4
        cmp     x14, #5
        b.eq    b004_c05_after5
        cmp     x14, #6
        b.eq    b004_c05_after6
        b       b004_c05_after7

b004_c05:   // Control & Speculation: 8 outer BTB-miss redirects precede 8 target BL
        mov     x9, #0                 // result accumulator
b004_c05_outer0:
        mov     x14, #0
        b       b004_c05_target
        nop
b004_c05_after0:
b004_c05_outer1:
        mov     x14, #1
        b       b004_c05_target
        nop
b004_c05_after1:
b004_c05_outer2:
        mov     x14, #2
        b       b004_c05_target
        nop
b004_c05_after2:
b004_c05_outer3:
        mov     x14, #3
        b       b004_c05_target
        nop
b004_c05_after3:
b004_c05_outer4:
        mov     x14, #4
        b       b004_c05_target
        nop
b004_c05_after4:
b004_c05_outer5:
        mov     x14, #5
        b       b004_c05_target
        nop
b004_c05_after5:
b004_c05_outer6:
        mov     x14, #6
        b       b004_c05_target
        nop
b004_c05_after6:
b004_c05_outer7:
        mov     x14, #7
        b       b004_c05_target
        nop
b004_c05_after7:
        b       b004_done

b004_done:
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