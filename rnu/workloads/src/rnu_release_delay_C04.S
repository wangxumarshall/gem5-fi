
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

    mov x21, #0
    mov x20, #16
1:
    mov x11, #91
    mov x0, #1
    mov x1, #2
    mov x2, #3
    mov x3, #4
    mov x4, #5
    mov x5, #6
    mov x6, #7
    mov x7, #8
    mov x8, #9
    mov x12, #10
    mov x13, #11
    mov x14, #12
    mov x15, #13
    mov x16, #14
    mov x17, #15
    mov x18, #16
    mov x22, #17
    mov x23, #18
    mov x24, #19
    mov x25, #20
    add x21, x21, x11
    subs x20, x20, #1
    b.ne 1b
    mov x0, x21
    bl print_hex

    mov x0, #0
    mov x8, #93
    svc #0
