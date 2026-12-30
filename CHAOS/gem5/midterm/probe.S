// Tiny standalone AArch64 SE workload. No database or host files.
.global _start
.text
_start:
    mov x15, #16
    adr x14, cell
    mov x11, #0xffffffff
producer:
    mov x12, #2
    fmov s0, #1.0
    mov w3, #1
    movk w3, #0x3380, lsl #16
    fmov s1, w3
loop:
    b landing
    nop
landing:
    add x10, x11, x12
    mov x9, x10
fp:
    fadd s2, s0, s1
    str x10, [x14]
load:
    ldr x13, [x14]
    subs x15, x15, #1
    b.ne loop
    mov x0, #1
    adr x1, done
    mov x2, #8
    mov x8, #64
    svc #0
    mov x0, #0
    mov x8, #93
    svc #0
done: .ascii "SE_DONE\n"
.data
.balign 64
cell: .quad 0
