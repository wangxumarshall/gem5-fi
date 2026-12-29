// Deterministic ARM64 SE demo workload for IDU-M001 (decode ADD as SUB).
// The target ADD is followed by a store and reload (memory path) and a
// downstream add; the computed value is printed as 16 hex digits. No
// self-check: the host comparator derives the expected value independently.
.global _start
.text
_start:
    mov x11, #0xffffffff
    mov x12, #2
    mov x7, #7
    adr x14, cell
landing:
    add x10, x11, x12          // target: ADD -> SUB decode fault
    str x10, [x14]             // consumer 1: wrong data stored to memory
    ldr x15, [x14]             // reload same memory cell
    add x13, x15, x7           // consumer 2: downstream computation
    adr x1, buf
    add x2, x1, #24
    mov x3, x13
    mov x4, #16
hexloop:
    and x5, x3, #15
    cmp x5, #10
    b.lt digit
    add x5, x5, #87
    b hexstore
digit:
    add x5, x5, #48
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
.balign 64
cell: .quad 0
buf: .ascii "RESULT=0x0000000000000000\n"
