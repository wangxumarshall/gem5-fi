// ISU-W02 NEON wake-defer workload. Build with -DCTX=1..5.
    .text
    .global _start
    .global isu_target
_start:
    mov x20, #1024
    mov x21, #0
    mov x22, #0
    adr x26, vec2
    ldr q2, [x26]
    adr x27, vec4
    ldr q4, [x27]
    adr x28, vec5
    ldr q5, [x28]
    adr x29, pattern
1:
#if CTX == 1
    fdiv v1.4s, v4.4s, v5.4s
isu_target:
    eor  v0.16b, v1.16b, v2.16b
    addv b3, v0.16b
    umov w9, v3.b[0]
    add  x21, x21, x9
#elif CTX == 2
    mul  v1.4s, v4.4s, v5.4s
isu_target:
    eor  v0.16b, v1.16b, v2.16b
    addv b3, v0.16b
    umov w9, v3.b[0]
    add  x21, x21, x9
#elif CTX == 3
    fdiv v1.4s, v4.4s, v5.4s
isu_target:
    eor  v0.16b, v1.16b, v2.16b
    movi v0.16b, #0
    addv b3, v2.16b
    umov w9, v3.b[0]
    add  x21, x21, x9
#elif CTX == 4
    fdiv v1.4s, v4.4s, v5.4s
isu_target:
    eor  v0.16b, v1.16b, v2.16b
    eor  v6.16b, v0.16b, v4.16b
    addv b3, v6.16b
    umov w9, v3.b[0]
    add  x21, x21, x9
#else
    and  x25, x22, #63
    ldrb w25, [x29, x25]
    cbnz w25, 2f
    fdiv v1.4s, v4.4s, v5.4s
isu_target:
    eor  v0.16b, v1.16b, v2.16b
    addv b3, v0.16b
    umov w9, v3.b[0]
    add  x21, x21, x9
    b    3f
2:
    addv b3, v2.16b
    umov w9, v3.b[0]
    add  x21, x21, x9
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
vec2: .byte 0x0f,0x01,0x23,0x45,0x67,0x89,0xab,0xcd,0xef,0x11,0x22,0x33,0x44,0x55,0x66,0x77
vec4: .byte 0x10,0x00,0x00,0x00,0x20,0x00,0x00,0x00,0x30,0x00,0x00,0x00,0x40,0x00,0x00,0x00
vec5: .byte 0x02,0x00,0x00,0x00,0x04,0x00,0x00,0x00,0x08,0x00,0x00,0x00,0x10,0x00,0x00,0x00
pattern:
    .byte 1,0,1,1,0,1,0,0,1,0,1,1,1,0,0,1
    .byte 0,1,1,0,1,0,1,0,1,1,0,0,1,0,1,0
    .byte 1,1,0,1,0,0,1,0,1,0,1,1,0,1,0,0
    .byte 0,1,0,1,1,0,1,1,0,0,1,0,1,1,0,1
newline: .byte 10
outbuf:  .skip 16
