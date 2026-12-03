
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
init_ldr0:
    ldr x10, [x9]
    ldr x9, =D1
init_ldr1:
    ldr x10, [x9]
    ldr x9, =D2
init_ldr2:
    ldr x10, [x9]
    ldr x9, =D3
init_ldr3:
    ldr x10, [x9]
.Lre:
    ldr x9, =F0
    ldr x10, [x9]
    ldr x9, =F1
    ldr x10, [x9]
    ldr x9, =F2
    ldr x10, [x9]
    ldr x9, =F3
    ldr x10, [x9]
    ldr x9, =F4
    ldr x10, [x9]
    ldr x9, =F5
    ldr x10, [x9]
    ldr x9, =F6
    ldr x10, [x9]
    ldr x9, =F7
    ldr x10, [x9]
    dmb ish
    ldr x9, =D0
reload_pc0:
    ldr x0, [x9]
tgt_ldr0:
    ldr x1, [x9, #8]
tgt_ldr2_0:
    ldr x2, [x9, #16]
cons_pc0:
    add x0, x0, x1
cons2_pc0:
    add x0, x0, x2
acc_pc0:
    add x22, x22, x0
    ldr x9, =F0
    ldr x10, [x9]
    ldr x9, =F1
    ldr x10, [x9]
    ldr x9, =F2
    ldr x10, [x9]
    ldr x9, =F3
    ldr x10, [x9]
    ldr x9, =F4
    ldr x10, [x9]
    ldr x9, =F5
    ldr x10, [x9]
    ldr x9, =F6
    ldr x10, [x9]
    ldr x9, =F7
    ldr x10, [x9]
    dmb ish
    ldr x9, =D1
reload_pc1:
    ldr x0, [x9]
tgt_ldr1:
    ldr x1, [x9, #8]
tgt_ldr2_1:
    ldr x2, [x9, #16]
cons_pc1:
    add x0, x0, x1
cons2_pc1:
    add x0, x0, x2
acc_pc1:
    add x22, x22, x0
    ldr x9, =F0
    ldr x10, [x9]
    ldr x9, =F1
    ldr x10, [x9]
    ldr x9, =F2
    ldr x10, [x9]
    ldr x9, =F3
    ldr x10, [x9]
    ldr x9, =F4
    ldr x10, [x9]
    ldr x9, =F5
    ldr x10, [x9]
    ldr x9, =F6
    ldr x10, [x9]
    ldr x9, =F7
    ldr x10, [x9]
    dmb ish
    ldr x9, =D2
reload_pc2:
    ldr x0, [x9]
tgt_ldr2:
    ldr x1, [x9, #8]
tgt_ldr2_2:
    ldr x2, [x9, #16]
cons_pc2:
    add x0, x0, x1
cons2_pc2:
    add x0, x0, x2
acc_pc2:
    add x22, x22, x0
    ldr x9, =F0
    ldr x10, [x9]
    ldr x9, =F1
    ldr x10, [x9]
    ldr x9, =F2
    ldr x10, [x9]
    ldr x9, =F3
    ldr x10, [x9]
    ldr x9, =F4
    ldr x10, [x9]
    ldr x9, =F5
    ldr x10, [x9]
    ldr x9, =F6
    ldr x10, [x9]
    ldr x9, =F7
    ldr x10, [x9]
    dmb ish
    ldr x9, =D3
reload_pc3:
    ldr x0, [x9]
tgt_ldr3:
    ldr x1, [x9, #8]
tgt_ldr2_3:
    ldr x2, [x9, #16]
cons_pc3:
    add x0, x0, x1
cons2_pc3:
    add x0, x0, x2
acc_pc3:
    add x22, x22, x0
    mov x0, x22
    bl cfi_print
    mov x0, #0
    mov x8, #93
    svc #0
.section .bss
.balign 4096
D0:
    .skip 64
    .skip 4032
D1:
    .skip 64
    .skip 4032
D2:
    .skip 64
    .skip 4032
D3:
    .skip 64
    .skip 4032
F0:
    .skip 64
    .skip 4032
F1:
    .skip 64
    .skip 4032
F2:
    .skip 64
    .skip 4032
F3:
    .skip 64
    .skip 4032
F4:
    .skip 64
    .skip 4032
F5:
    .skip 64
    .skip 4032
F6:
    .skip 64
    .skip 4032
F7:
    .skip 64

.section .bss
.balign 64
outbuf: .skip 256
