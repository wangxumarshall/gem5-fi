
.arch armv8-a
.text
.global _start

// print_hex: x0 = value, writes 16 lowercase hex digits + newline.
print_hex:
    sub sp, sp, #32
    mov x1, sp
    mov x6, #60
1:
    lsr x5, x0, x6
    and x5, x5, #15
    cmp x5, #9
    add x5, x5, #48
    b.ls 2f
    add x5, x5, #39
2:
    strb w5, [x1], #1
    subs x6, x6, #4
    b.ge 1b
    mov w5, #10
    strb w5, [x1], #1
    mov x0, #1
    mov x1, sp
    mov x2, #17
    mov x8, #64
    svc #0
    add sp, sp, #32
    ret

_start:

    mov x19, #159
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    mov x21, #0
    mov x22, #0
    mov x20, #24
1:
    and x9, x20, #1
    add x9, x9, #0
    add x9, x9, #0
    add x9, x9, #0
    add x9, x9, #0
    add x9, x9, #0
    add x9, x9, #0
    add x9, x9, #0
    add x9, x9, #0
    add x9, x9, #0
    add x9, x9, #0
    add x9, x9, #0
    add x9, x9, #0
m4_branch:
    cbnz x9, 2f
    b 3f
2:
.p2align 4
m2_producer:
    mov x11, #57
m2_consumer:
    add x10, x11, #7
    add x21, x21, x10
    add x22, x22, x11
3:
    subs x20, x20, #1
    b.ne 1b
    mov x0, x21
    bl print_hex
    mov x0, x22
    bl print_hex

    mov x0, #0
    mov x8, #93
    svc #0
