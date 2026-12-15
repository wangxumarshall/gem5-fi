// ISU-W04 IntAlu FU-request route workload. Build with -DCTX=1..5.
    .text
    .global _start
    .global isu_target
_start:
    mov x20, #1024
    mov x21, #0
    mov x22, #0
    mov x11, #11
    mov x12, #17
    adr x26, pattern
1:
#if CTX == 1
isu_target:
    add x10, x11, #7
    add x21, x21, x10
#elif CTX == 2
isu_target:
    sub x10, x11, #5
    add x21, x21, x10
#elif CTX == 3
isu_target:
    add x10, x11, #7
    mov x10, #3
    add x21, x21, x11
#elif CTX == 4
isu_target:
    add x10, x11, #7
    add x14, x10, x11
    eor x15, x14, x12
    add x21, x21, x15
#else
    and  x25, x22, #63
    ldrb w25, [x26, x25]
    cbnz w25, 2f
isu_target:
    add  x10, x11, #7
    add  x21, x21, x10
    b    3f
2:
    add  x21, x21, #1
3:
#endif
    add  x22, x22, #1
    cmp  x22, x20
    b.lo 1b
    bl   print_hex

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
