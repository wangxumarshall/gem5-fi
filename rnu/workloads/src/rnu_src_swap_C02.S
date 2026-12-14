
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

    mov x11, #20
    add x11, x11, #3
    mov x12, #3
    add x12, x12, #4
    mov x21, #0
    mov x20, #16
1:
target_sub:
    sub x10, x11, x12
    add x21, x21, x10
    subs x20, x20, #1
    b.ne 1b
    mov x0, x21
    bl print_hex

    mov x0, #0
    mov x8, #93
    svc #0
