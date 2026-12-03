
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
    ldr x9, =A
    ldr x10, =B
    ldr x20, =64
    mov x22, #0
    ldr x11, [x9]
    ldr x12, [x10]
.Lloop:
target_ldr:
    ldr x0, [x9]
cmp_pc:
    cmp x0, x11
branch_pc:
    b.ne .Ltake
    mov x0, #0
    b .Lmerge
.Ltake:
take_pc:
    eor x0, x0, x10
.Lmerge:
consumer_pc:
    add x22, x22, x0
    subs x20, x20, #1
    b.ne .Lloop
    mov x0, x22
    bl cfi_print
    mov x0, #0
    mov x8, #93
    svc #0
.section .data
.balign 4096
A:
    .quad 0xAAAAAAAAAAAAAAAA
    .balign 4096
B:
    .quad 0xBBBBBBBBBBBBBBBB

.section .bss
.balign 64
outbuf: .skip 256
