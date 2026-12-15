
.arch armv8-a
.text
.global _start

// print_res: write "RESULT=0x" + 16 lowercase hex digits + newline
print_res:
    sub sp, sp, #64
    mov x9, sp
    mov w5, #82
    strb w5, [x9], #1
    mov w5, #69
    strb w5, [x9], #1
    mov w5, #83
    strb w5, [x9], #1
    mov w5, #85
    strb w5, [x9], #1
    mov w5, #76
    strb w5, [x9], #1
    mov w5, #84
    strb w5, [x9], #1
    mov w5, #61
    strb w5, [x9], #1
    mov w5, #48
    strb w5, [x9], #1
    mov w5, #120
    strb w5, [x9], #1
    mov x6, #60
1:
    lsr x5, x0, x6
    and x5, x5, #15
    cmp x5, #9
    add x5, x5, #48
    b.ls 2f
    add x5, x5, #39
2:
    strb w5, [x9], #1
    subs x6, x6, #4
    b.ge 1b
    mov w5, #10
    strb w5, [x9], #1
    mov x2, x9
    mov x3, sp
    sub x2, x2, x3
    mov x0, #1
    mov x1, sp
    mov x8, #64
    svc #0
    add sp, sp, #64
    ret

_start:

    adr x20, array
    mov x21, #0
    mov x22, #16
    mov x25, #0
1:
    cmp x25, #0
    b.eq 2f
target_op:
    ldr x10, [x20]
    add x21, x21, x10
2:
    mov x25, #1
    subs x22, x22, #1
    b.ne 1b
    add x21, x21, #7
    mov x0, x21
    bl print_res

    mov x0, #0
    mov x8, #93
    svc #0

.data
.align 3
array:
    .quad 17, 27, 37, 47, 57, 67
