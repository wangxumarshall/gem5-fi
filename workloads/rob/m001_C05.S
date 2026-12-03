.section .text
.global _start
_start:

    mov x1, #91
    mov x2, #26
    mov x10, #3
.Lc05_outer:
    mov x9, #0
    mov x11, #1
.Lc05_train:
    cmp x11, #0
    b.eq .Lc05_good
    add x9, x9, #1
    cmp x9, #64
    b.ne .Lc05_train
    mov x11, #0
    b .Lc05_train
.Lc05_good:
target_m001_c05:
    add x3, x1, x2
    add x5, x3, #7
    sub x10, x10, #1
    cbnz x10, .Lc05_outer
    b _print_result


.section .text
// _print_result: x5 = result
_print_result:
    adrp x1, outbuf
    add  x1, x1, :lo12:outbuf
    mov  w2, #'R'; strb w2, [x1], #1
    mov  w2, #'E'; strb w2, [x1], #1
    mov  w2, #'S'; strb w2, [x1], #1
    mov  w2, #'U'; strb w2, [x1], #1
    mov  w2, #'L'; strb w2, [x1], #1
    mov  w2, #'T'; strb w2, [x1], #1
    mov  w2, #'='; strb w2, [x1], #1
    add  x3, x1, #24
    mov  x4, x3
    mov  x6, x5
.Ldigit:
    mov  x7, #10
    udiv x8, x6, x7
    msub x9, x8, x7, x6
    add  w9, w9, #'0'
    strb w9, [x4, #-1]!
    mov  x6, x8
    cbnz x6, .Ldigit
.Lcopy:
    ldrb w9, [x4], #1
    strb w9, [x1], #1
    cmp  x4, x3
    b.lo .Lcopy
    mov  w2, #'\n'
    strb w2, [x1]
    adrp x0, outbuf
    add  x0, x0, :lo12:outbuf
    sub  x2, x1, x0
    add  x2, x2, #1
    mov  x1, x0
    mov  x0, #1
    mov  x8, #64
    svc  #0
    mov  x0, x5
    and  x0, x0, #0xff
    mov  x8, #93
    svc  #0
    b .   // unreachable
.section .bss
    .balign 8
outbuf:
    .skip 128
