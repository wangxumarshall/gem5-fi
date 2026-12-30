// Deterministic ARM64 SE demo workload for IEX-M001 (64-bit ADD result
// fault). The target add carries over the 32-bit boundary so IEX-M001 is
// eligible; the result is used by a downstream add and printed as a 16-digit
// hex value. The program performs no self-check: the host comparator derives
// the expected value independently.
.global _start
.text
_start:
    mov x11, #0xffffffff
    mov x12, #2
    mov x7, #7
target_add:
    add x10, x11, x12          // target: 0xffffffff + 2 = 0x100000001
    add x13, x10, x7           // downstream consumer: normal 0x100000008
    adr x1, buf
    add x2, x1, #24            // last hex digit (buf+9..24 is 16 chars)
    mov x3, x13
    mov x4, #16
hexloop:
    and x5, x3, #15
    cmp x5, #10
    b.lt digit
    add x5, x5, #87            // 'a' - 10
    b hexstore
digit:
    add x5, x5, #48            // '0'
hexstore:
    strb w5, [x2]
    lsr x3, x3, #4
    sub x2, x2, #1
    subs x4, x4, #1
    b.ne hexloop
    mov x0, #1
    adr x1, buf
    mov x2, #26
    mov x8, #64
    svc #0
    mov x0, #0
    mov x8, #93
    svc #0
.data
buf: .ascii "RESULT=0x0000000000000000\n"
