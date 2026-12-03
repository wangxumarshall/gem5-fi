.section .text
.global _start
_start:

    mov x10, #5
.Lc04:
    mov x1, #77
    mov x2, #19
target_m001_c04:
    add x3, x1, x2
    add x4, x3, #2
    add x5, x3, #5
    add x5, x5, x4
    sub x5, x5, x3
    sub x10, x10, #1
    cbnz x10, .Lc04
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
