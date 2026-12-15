// ISU-W01 integer local-ready workload. Build with -DCTX=1..5.
    .text
    .global _start
    .global isu_target
_start:
    mov x20, #1024
    mov x21, #0
    mov x22, #0
    ldr x23, =0x12345678
    mov x24, #3
    adr x26, pattern
1:
#if CTX == 1
    udiv x10, x23, x24
isu_target:
    add  x13, x10, #7
    add  x21, x21, x13
#elif CTX == 2
    mul  x10, x23, x24
isu_target:
    add  x13, x10, #7
    add  x21, x21, x13
#elif CTX == 3
    udiv x10, x23, x24
isu_target:
    add  x13, x10, #7
    mov  x13, #0
    add  x21, x21, x23
#elif CTX == 4
    udiv x10, x23, x24
isu_target:
    add  x13, x10, #7
    add  x14, x13, x21
    eor  x15, x14, x23
    add  x21, x15, #1
#else
    and  x25, x22, #63
    ldrb w25, [x26, x25]
    cbnz w25, 2f
    udiv x10, x23, x24
isu_target:
    add  x13, x10, #7
    add  x21, x21, x13
    b    3f
2:
    add  x21, x21, #1
3:
#endif
    add  x23, x23, #1
    add  x22, x22, #1
    cmp  x22, x20
    b.lo 1b
    bl   print_hex

// x21 = value to print.
print_hex:
    adr  x0, outbuf
    mov  x1, x21
    mov  x2, #16
4:
    sub  x2, x2, #1
    and  x3, x1, #15
    cmp  x3, #10
    add  x3, x3, #'0'
    b.lo 5f
    add  x3, x3, #7
5:
    strb w3, [x0, x2]
    lsr  x1, x1, #4
    cbnz x2, 4b
    mov  x0, #1
    adr  x1, outbuf
    mov  x2, #16
    mov  x8, #64
    svc  #0
    mov  x0, #1
    adr  x1, newline
    mov  x2, #1
    mov  x8, #64
    svc  #0
    mov  x0, #0
    mov  x8, #93
    svc  #0

    .data
    .align 4
pattern:
    .byte 1,0,1,1,0,1,0,0,1,0,1,1,1,0,0,1
    .byte 0,1,1,0,1,0,1,0,1,1,0,0,1,0,1,0
    .byte 1,1,0,1,0,0,1,0,1,0,1,1,0,1,0,0
    .byte 0,1,0,1,1,0,1,1,0,0,1,0,1,1,0,1
newline: .byte 10
outbuf:  .skip 16
