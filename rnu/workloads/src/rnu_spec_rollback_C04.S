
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
    mov x20, #72
1:
m4_reset:
    mov x11, #104
    cmp x20, #64
    b.hi 2f
    sub x10, x20, #1
    and x10, x10, #63
    mov x9, #0xF10B
    movk x9, #0xC5A2, lsl #16
    movk x9, #0x9D6A, lsl #32
    movk x9, #0xE7B3, lsl #48
    lsr x9, x9, x10
    and x9, x9, #1
    add x9, x9, #0
    add x9, x9, #0
    add x9, x9, #0
    add x9, x9, #0
m4_branch:
    cbnz x9, 2f
    b 3f
2:
m4_wrong_writer:
    mov x11, #204
    nop
    nop
    b 3f
3:
m4_correct_consumer:
    add x10, x11, #7
    add x12, x10, #3
    add x13, x12, #5
    add x21, x21, x13
    subs x20, x20, #1
    b.ne 1b
    mov x0, x21
    bl print_hex

    mov x0, #0
    mov x8, #93
    svc #0
