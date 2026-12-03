
.arch armv8-a
.text
.global _start
_start:
    bl cfi_run
    mov x0, #0
    mov x8, #93
    svc #0

cfi_print:
    stp x29, x30, [sp, #-16]!
    stp x19, x20, [sp, #-16]!
    mov x19, x0
    ldr x20, =outbuf
    mov x0, x19
    mov x1, x20
    bl cfi_hex
    mov x2, #17
    mov x1, x20
    mov x0, #1
    mov x8, #64
    svc #0
    ldp x19, x20, [sp], #16
    ldp x29, x30, [sp], #16
    ret

cfi_hex:
    mov x2, #16
    ldr x3, =cfi_digits
1:
    lsr x4, x0, #60
    and x4, x4, #15
    ldrb w5, [x3, x4]
    strb w5, [x1], #1
    lsl x0, x0, #4
    subs x2, x2, #1
    b.ne 1b
    mov w5, #10
    strb w5, [x1]
    ret

.section .rodata
cfi_digits: .asciz "0123456789abcdef"
.text

cfi_run:
    mov x22, #0
    ldr x9, =D0
    ldr x10, [x9, #0]
    ldr x10, [x9, #16384]
    add x11, x9, #8, lsl #12
    ldr x10, [x11]
    add x11, x9, #12, lsl #12
    ldr x10, [x11]
    add x11, x9, #16, lsl #12
    ldr x10, [x11]
    add x11, x9, #20, lsl #12
    ldr x10, [x11]
    add x11, x9, #24, lsl #12
    ldr x10, [x11]
    add x11, x9, #28, lsl #12
    ldr x10, [x11]
    add x11, x9, #32, lsl #12
    ldr x10, [x11]
    add x11, x9, #36, lsl #12
    ldr x10, [x11]
    add x11, x9, #40, lsl #12
    ldr x10, [x11]
    add x11, x9, #44, lsl #12
    ldr x10, [x11]
    add x11, x9, #48, lsl #12
    ldr x10, [x11]
    add x11, x9, #52, lsl #12
    ldr x10, [x11]
    add x11, x9, #56, lsl #12
    ldr x10, [x11]
    add x11, x9, #60, lsl #12
    ldr x10, [x11]
    ldr x21, =CTRL
    ldr x21, [x21]
branch_pc0:
    cbnz x21, .Lc0
    b .Lskip0
.Lc0:
    add x11, x9, #64, lsl #12
C_first_pc0:
    ldr x10, [x11]
.Lskip0:
    ldr x10, [x9, #64]
    ldr x10, [x9, #16448]
    add x11, x9, #8, lsl #12
    add x11, x11, #64
    ldr x10, [x11]
    add x11, x9, #12, lsl #12
    add x11, x11, #64
    ldr x10, [x11]
    add x11, x9, #16, lsl #12
    add x11, x11, #64
    ldr x10, [x11]
    add x11, x9, #20, lsl #12
    add x11, x11, #64
    ldr x10, [x11]
    add x11, x9, #24, lsl #12
    add x11, x11, #64
    ldr x10, [x11]
    add x11, x9, #28, lsl #12
    add x11, x11, #64
    ldr x10, [x11]
    add x11, x9, #32, lsl #12
    add x11, x11, #64
    ldr x10, [x11]
    add x11, x9, #36, lsl #12
    add x11, x11, #64
    ldr x10, [x11]
    add x11, x9, #40, lsl #12
    add x11, x11, #64
    ldr x10, [x11]
    add x11, x9, #44, lsl #12
    add x11, x11, #64
    ldr x10, [x11]
    add x11, x9, #48, lsl #12
    add x11, x11, #64
    ldr x10, [x11]
    add x11, x9, #52, lsl #12
    add x11, x11, #64
    ldr x10, [x11]
    add x11, x9, #56, lsl #12
    add x11, x11, #64
    ldr x10, [x11]
    add x11, x9, #60, lsl #12
    add x11, x11, #64
    ldr x10, [x11]
    ldr x21, =CTRL
    ldr x21, [x21]
branch_pc1:
    cbnz x21, .Lc1
    b .Lskip1
.Lc1:
    add x11, x9, #64, lsl #12
    add x11, x11, #64
C_first_pc1:
    ldr x10, [x11]
.Lskip1:
    ldr x10, [x9, #128]
    ldr x10, [x9, #16512]
    add x11, x9, #8, lsl #12
    add x11, x11, #128
    ldr x10, [x11]
    add x11, x9, #12, lsl #12
    add x11, x11, #128
    ldr x10, [x11]
    add x11, x9, #16, lsl #12
    add x11, x11, #128
    ldr x10, [x11]
    add x11, x9, #20, lsl #12
    add x11, x11, #128
    ldr x10, [x11]
    add x11, x9, #24, lsl #12
    add x11, x11, #128
    ldr x10, [x11]
    add x11, x9, #28, lsl #12
    add x11, x11, #128
    ldr x10, [x11]
    add x11, x9, #32, lsl #12
    add x11, x11, #128
    ldr x10, [x11]
    add x11, x9, #36, lsl #12
    add x11, x11, #128
    ldr x10, [x11]
    add x11, x9, #40, lsl #12
    add x11, x11, #128
    ldr x10, [x11]
    add x11, x9, #44, lsl #12
    add x11, x11, #128
    ldr x10, [x11]
    add x11, x9, #48, lsl #12
    add x11, x11, #128
    ldr x10, [x11]
    add x11, x9, #52, lsl #12
    add x11, x11, #128
    ldr x10, [x11]
    add x11, x9, #56, lsl #12
    add x11, x11, #128
    ldr x10, [x11]
    add x11, x9, #60, lsl #12
    add x11, x11, #128
    ldr x10, [x11]
    ldr x21, =CTRL
    ldr x21, [x21]
branch_pc2:
    cbnz x21, .Lc2
    b .Lskip2
.Lc2:
    add x11, x9, #64, lsl #12
    add x11, x11, #128
C_first_pc2:
    ldr x10, [x11]
.Lskip2:
    ldr x10, [x9, #192]
    ldr x10, [x9, #16576]
    add x11, x9, #8, lsl #12
    add x11, x11, #192
    ldr x10, [x11]
    add x11, x9, #12, lsl #12
    add x11, x11, #192
    ldr x10, [x11]
    add x11, x9, #16, lsl #12
    add x11, x11, #192
    ldr x10, [x11]
    add x11, x9, #20, lsl #12
    add x11, x11, #192
    ldr x10, [x11]
    add x11, x9, #24, lsl #12
    add x11, x11, #192
    ldr x10, [x11]
    add x11, x9, #28, lsl #12
    add x11, x11, #192
    ldr x10, [x11]
    add x11, x9, #32, lsl #12
    add x11, x11, #192
    ldr x10, [x11]
    add x11, x9, #36, lsl #12
    add x11, x11, #192
    ldr x10, [x11]
    add x11, x9, #40, lsl #12
    add x11, x11, #192
    ldr x10, [x11]
    add x11, x9, #44, lsl #12
    add x11, x11, #192
    ldr x10, [x11]
    add x11, x9, #48, lsl #12
    add x11, x11, #192
    ldr x10, [x11]
    add x11, x9, #52, lsl #12
    add x11, x11, #192
    ldr x10, [x11]
    add x11, x9, #56, lsl #12
    add x11, x11, #192
    ldr x10, [x11]
    add x11, x9, #60, lsl #12
    add x11, x11, #192
    ldr x10, [x11]
    ldr x21, =CTRL
    ldr x21, [x21]
branch_pc3:
    cbnz x21, .Lc3
    b .Lskip3
.Lc3:
    add x11, x9, #64, lsl #12
    add x11, x11, #192
C_first_pc3:
    ldr x10, [x11]
.Lskip3:
    add x11, x9, #8, lsl #12
    ldr x10, [x11]
    add x11, x9, #12, lsl #12
    ldr x10, [x11]
    add x11, x9, #16, lsl #12
    ldr x10, [x11]
    add x11, x9, #20, lsl #12
    ldr x10, [x11]
    add x11, x9, #24, lsl #12
    ldr x10, [x11]
    add x11, x9, #28, lsl #12
    ldr x10, [x11]
    add x11, x9, #32, lsl #12
    ldr x10, [x11]
    add x11, x9, #36, lsl #12
    ldr x10, [x11]
    add x11, x9, #64, lsl #12
C_second_pc0:
    ldr x10, [x11]
    dmb ish
B_probe_pc0:
    ldr x0, [x9, #16384]
cons_pc0:
    add x22, x22, x0
    add x11, x9, #8, lsl #12
    add x11, x11, #64
    ldr x10, [x11]
    add x11, x9, #12, lsl #12
    add x11, x11, #64
    ldr x10, [x11]
    add x11, x9, #16, lsl #12
    add x11, x11, #64
    ldr x10, [x11]
    add x11, x9, #20, lsl #12
    add x11, x11, #64
    ldr x10, [x11]
    add x11, x9, #24, lsl #12
    add x11, x11, #64
    ldr x10, [x11]
    add x11, x9, #28, lsl #12
    add x11, x11, #64
    ldr x10, [x11]
    add x11, x9, #32, lsl #12
    add x11, x11, #64
    ldr x10, [x11]
    add x11, x9, #36, lsl #12
    add x11, x11, #64
    ldr x10, [x11]
    add x11, x9, #64, lsl #12
    add x11, x11, #64
C_second_pc1:
    ldr x10, [x11]
    dmb ish
B_probe_pc1:
    ldr x0, [x9, #16448]
cons_pc1:
    add x22, x22, x0
    add x11, x9, #8, lsl #12
    add x11, x11, #128
    ldr x10, [x11]
    add x11, x9, #12, lsl #12
    add x11, x11, #128
    ldr x10, [x11]
    add x11, x9, #16, lsl #12
    add x11, x11, #128
    ldr x10, [x11]
    add x11, x9, #20, lsl #12
    add x11, x11, #128
    ldr x10, [x11]
    add x11, x9, #24, lsl #12
    add x11, x11, #128
    ldr x10, [x11]
    add x11, x9, #28, lsl #12
    add x11, x11, #128
    ldr x10, [x11]
    add x11, x9, #32, lsl #12
    add x11, x11, #128
    ldr x10, [x11]
    add x11, x9, #36, lsl #12
    add x11, x11, #128
    ldr x10, [x11]
    add x11, x9, #64, lsl #12
    add x11, x11, #128
C_second_pc2:
    ldr x10, [x11]
    dmb ish
B_probe_pc2:
    ldr x0, [x9, #16512]
cons_pc2:
    add x22, x22, x0
    add x11, x9, #8, lsl #12
    add x11, x11, #192
    ldr x10, [x11]
    add x11, x9, #12, lsl #12
    add x11, x11, #192
    ldr x10, [x11]
    add x11, x9, #16, lsl #12
    add x11, x11, #192
    ldr x10, [x11]
    add x11, x9, #20, lsl #12
    add x11, x11, #192
    ldr x10, [x11]
    add x11, x9, #24, lsl #12
    add x11, x11, #192
    ldr x10, [x11]
    add x11, x9, #28, lsl #12
    add x11, x11, #192
    ldr x10, [x11]
    add x11, x9, #32, lsl #12
    add x11, x11, #192
    ldr x10, [x11]
    add x11, x9, #36, lsl #12
    add x11, x11, #192
    ldr x10, [x11]
    add x11, x9, #64, lsl #12
    add x11, x11, #192
C_second_pc3:
    ldr x10, [x11]
    dmb ish
B_probe_pc3:
    ldr x0, [x9, #16576]
cons_pc3:
    add x22, x22, x0
    mov x0, x22
    bl cfi_print
    mov x0, #0
    mov x8, #93
    svc #0
.section .bss
.balign 4096
D0:
    .skip 1114112
.section .data
.balign 64
CTRL:
    .quad 1

.section .bss
.balign 64
outbuf: .skip 256
