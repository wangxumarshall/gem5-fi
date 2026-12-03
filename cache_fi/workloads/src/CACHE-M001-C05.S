
.arch armv8-a
.text
.global _start
_start:
    bl cfi_run
    mov x0, #0
    mov x8, #93
    svc #0

cfi_print:
    stp x29, x30, [sp, #-16]!
    stp x19, x20, [sp, #-16]!
    mov x19, x0
    ldr x20, =outbuf
    mov x0, x19
    mov x1, x20
    bl cfi_hex
    mov x2, #17
    mov x1, x20
    mov x0, #1
    mov x8, #64
    svc #0
    ldp x19, x20, [sp], #16
    ldp x29, x30, [sp], #16
    ret

cfi_hex:
    mov x2, #16
    ldr x3, =cfi_digits
1:
    lsr x4, x0, #60
    and x4, x4, #15
    ldrb w5, [x3, x4]
    strb w5, [x1], #1
    lsl x0, x0, #4
    subs x2, x2, #1
    b.ne 1b
    mov w5, #10
    strb w5, [x1]
    ret

.section .rodata
cfi_digits: .asciz "0123456789abcdef"
.text

cfi_run:
    mov x22, #0
    mov x20, #8
.Lc05loop:
    and x21, x20, #1
branch_pc0:
    cbnz x21, .Ltake0
    add x22, x22, #0x1000
    b .Ljoin0
.Ltake0:
    bl target0
consume_pc0:
    add x22, x22, x0
.Ljoin0:
    and x21, x20, #1
branch_pc1:
    cbnz x21, .Ltake1
    add x22, x22, #0x1000
    b .Ljoin1
.Ltake1:
    bl target1
consume_pc1:
    add x22, x22, x0
.Ljoin1:
    and x21, x20, #1
branch_pc2:
    cbnz x21, .Ltake2
    add x22, x22, #0x1000
    b .Ljoin2
.Ltake2:
    bl target2
consume_pc2:
    add x22, x22, x0
.Ljoin2:
    and x21, x20, #1
branch_pc3:
    cbnz x21, .Ltake3
    add x22, x22, #0x1000
    b .Ljoin3
.Ltake3:
    bl target3
consume_pc3:
    add x22, x22, x0
.Ljoin3:
    and x21, x20, #1
branch_pc4:
    cbnz x21, .Ltake4
    add x22, x22, #0x1000
    b .Ljoin4
.Ltake4:
    bl target4
consume_pc4:
    add x22, x22, x0
.Ljoin4:
    and x21, x20, #1
branch_pc5:
    cbnz x21, .Ltake5
    add x22, x22, #0x1000
    b .Ljoin5
.Ltake5:
    bl target5
consume_pc5:
    add x22, x22, x0
.Ljoin5:
    and x21, x20, #1
branch_pc6:
    cbnz x21, .Ltake6
    add x22, x22, #0x1000
    b .Ljoin6
.Ltake6:
    bl target6
consume_pc6:
    add x22, x22, x0
.Ljoin6:
    and x21, x20, #1
branch_pc7:
    cbnz x21, .Ltake7
    add x22, x22, #0x1000
    b .Ljoin7
.Ltake7:
    bl target7
consume_pc7:
    add x22, x22, x0
.Ljoin7:
    subs x20, x20, #1
    b.ne .Lc05loop
    mov x0, x22
    bl cfi_print
    mov x0, #0
    mov x8, #93
    svc #0
.section .text.target,"ax"
.balign 64
target0:
target_pc0:
    movz x0, #0x1234
    ret
.balign 64
target1:
target_pc1:
    movz x0, #0x1245
    ret
.balign 64
target2:
target_pc2:
    movz x0, #0x1256
    ret
.balign 64
target3:
target_pc3:
    movz x0, #0x5678
    ret
.balign 64
target4:
target_pc4:
    movz x0, #0x1278
    ret
.balign 64
target5:
target_pc5:
    movz x0, #0x1289
    ret
.balign 64
target6:
target_pc6:
    movz x0, #0x129a
    ret
.balign 64
target7:
target_pc7:
    movz x0, #0x12ab
    ret

.section .bss
.balign 64
outbuf: .skip 256
