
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
    bl target0
overwrite_pc0:
    movz x0, #0x7777
consume_pc0:
    add x22, x22, x0
consume2_pc0:
    add x22, x22, x0
    bl target1
overwrite_pc1:
    movz x0, #0x7777
consume_pc1:
    add x22, x22, x0
consume2_pc1:
    add x22, x22, x0
    bl target2
overwrite_pc2:
    movz x0, #0x7777
consume_pc2:
    add x22, x22, x0
consume2_pc2:
    add x22, x22, x0
    bl target3
overwrite_pc3:
    movz x0, #0x7777
consume_pc3:
    add x22, x22, x0
consume2_pc3:
    add x22, x22, x0
    bl target4
overwrite_pc4:
    movz x0, #0x7777
consume_pc4:
    add x22, x22, x0
consume2_pc4:
    add x22, x22, x0
    bl target5
overwrite_pc5:
    movz x0, #0x7777
consume_pc5:
    add x22, x22, x0
consume2_pc5:
    add x22, x22, x0
    bl target6
overwrite_pc6:
    movz x0, #0x7777
consume_pc6:
    add x22, x22, x0
consume2_pc6:
    add x22, x22, x0
    bl target7
overwrite_pc7:
    movz x0, #0x7777
consume_pc7:
    add x22, x22, x0
consume2_pc7:
    add x22, x22, x0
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
    movz x0, #0x3456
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
