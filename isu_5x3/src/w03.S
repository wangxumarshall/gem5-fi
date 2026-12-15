// ISU-W03 load ready-candidate selection workload. Build with -DCTX=1..5.
    .text
    .global _start
    .global isu_target
_start:
    mov x20, #1024
    mov x21, #0
    mov x22, #0
    adr x26, array
    adr x27, pattern
1:
    and x23, x22, #63
    lsl x23, x23, #2
#if CTX == 1
isu_target:
    ldr w9, [x26, x23]
    add x21, x21, x9
#elif CTX == 2
    add x24, x26, x23
isu_target:
    ldr w9, [x24]
    add x21, x21, x9
#elif CTX == 3
isu_target:
    ldr w9, [x26, x23]
    add x21, x21, x23
#elif CTX == 4
isu_target:
    ldr w9, [x26, x23]
    add x14, x9, x21
    eor x21, x14, x23
#else
    and  x25, x22, #63
    ldrb w25, [x27, x25]
    cbnz w25, 2f
isu_target:
    ldr  w9, [x26, x23]
    add  x21, x21, x9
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
array:
    .word 101,102,103,104,105,106,107,108
    .word 109,110,111,112,113,114,115,116
    .word 117,118,119,120,121,122,123,124
    .word 125,126,127,128,129,130,131,132
    .word 133,134,135,136,137,138,139,140
    .word 141,142,143,144,145,146,147,148
    .word 149,150,151,152,153,154,155,156
    .word 157,158,159,160,161,162,163,164
pattern:
    .byte 1,0,1,1,0,1,0,0,1,0,1,1,1,0,0,1
    .byte 0,1,1,0,1,0,1,0,1,1,0,0,1,0,1,0
    .byte 1,1,0,1,0,0,1,0,1,0,1,1,0,1,0,0
    .byte 0,1,0,1,1,0,1,1,0,0,1,0,1,1,0,1
newline: .byte 10
outbuf:  .skip 16
