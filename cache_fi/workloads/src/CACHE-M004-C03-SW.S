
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
    ldr x9, =D0
    ldr x10, =COLD
    ldr x1, =0x1000
sw_store_pc0:
    str x1, [x9, #0]
    ldr x1, =0x1001
sw_store_pc1:
    str x1, [x9, #16384]
    ldr x1, =0x1002
    add x11, x9, #8, lsl #12
sw_store_pc2:
    str x1, [x11]
    ldr x1, =0x1003
    add x11, x9, #12, lsl #12
sw_store_pc3:
    str x1, [x11]
    ldr x1, =0x1004
    add x11, x9, #16, lsl #12
sw_store_pc4:
    str x1, [x11]
    ldr x1, =0x1005
    add x11, x9, #20, lsl #12
sw_store_pc5:
    str x1, [x11]
    ldr x1, =0x1006
    add x11, x9, #24, lsl #12
sw_store_pc6:
    str x1, [x11]
    ldr x1, =0x1007
    add x11, x9, #28, lsl #12
sw_store_pc7:
    str x1, [x11]
    ldr x1, =0x1008
    add x11, x9, #32, lsl #12
sw_store_pc8:
    str x1, [x11]
    ldr x1, =0x1009
    add x11, x9, #36, lsl #12
sw_store_pc9:
    str x1, [x11]
    ldr x1, =0x100a
    add x11, x9, #40, lsl #12
sw_store_pc10:
    str x1, [x11]
    ldr x1, =0x100b
    add x11, x9, #44, lsl #12
sw_store_pc11:
    str x1, [x11]
    ldr x1, =0x100c
    add x11, x9, #48, lsl #12
sw_store_pc12:
    str x1, [x11]
    ldr x1, =0x100d
    add x11, x9, #52, lsl #12
sw_store_pc13:
    str x1, [x11]
    ldr x1, =0x100e
    add x11, x9, #56, lsl #12
sw_store_pc14:
    str x1, [x11]
    ldr x1, =0x100f
    add x11, x9, #60, lsl #12
sw_store_pc15:
    str x1, [x11]
    ldr x1, =0x1010
    add x11, x9, #64, lsl #12
sw_store_pc16:
    str x1, [x11]
sw_cold_pc0:
    ldr x1, [x10, #0]
sw_cold_pc1:
    ldr x1, [x10, #16384]
    add x11, x10, #8, lsl #12
sw_cold_pc2:
    ldr x1, [x11]
    add x11, x10, #12, lsl #12
sw_cold_pc3:
    ldr x1, [x11]
    add x11, x10, #16, lsl #12
sw_cold_pc4:
    ldr x1, [x11]
    add x11, x10, #20, lsl #12
sw_cold_pc5:
    ldr x1, [x11]
    add x11, x10, #24, lsl #12
sw_cold_pc6:
    ldr x1, [x11]
    add x11, x10, #28, lsl #12
sw_cold_pc7:
    ldr x1, [x11]
    add x11, x10, #32, lsl #12
sw_cold_pc8:
    ldr x1, [x11]
    add x11, x10, #36, lsl #12
sw_cold_pc9:
    ldr x1, [x11]
    add x11, x10, #40, lsl #12
sw_cold_pc10:
    ldr x1, [x11]
    add x11, x10, #44, lsl #12
sw_cold_pc11:
    ldr x1, [x11]
    add x11, x10, #48, lsl #12
sw_cold_pc12:
    ldr x1, [x11]
    add x11, x10, #52, lsl #12
sw_cold_pc13:
    ldr x1, [x11]
    add x11, x10, #56, lsl #12
sw_cold_pc14:
    ldr x1, [x11]
    add x11, x10, #60, lsl #12
sw_cold_pc15:
    ldr x1, [x11]
    add x11, x10, #64, lsl #12
sw_cold_pc16:
    ldr x1, [x11]
sw_load_pc0:
    ldr x0, [x9, #0]
sw_consume_pc0:
    add x3, x0, x0
sw_overwrite_pc0:
    movz x3, #0x1000
sw_final_pc0:
    add x22, x22, x3
sw_load_pc1:
    ldr x0, [x9, #16384]
sw_consume_pc1:
    add x3, x0, x0
sw_overwrite_pc1:
    movz x3, #0x1001
sw_final_pc1:
    add x22, x22, x3
    add x11, x9, #8, lsl #12
sw_load_pc2:
    ldr x0, [x11]
sw_consume_pc2:
    add x3, x0, x0
sw_overwrite_pc2:
    movz x3, #0x1002
sw_final_pc2:
    add x22, x22, x3
    add x11, x9, #12, lsl #12
sw_load_pc3:
    ldr x0, [x11]
sw_consume_pc3:
    add x3, x0, x0
sw_overwrite_pc3:
    movz x3, #0x1003
sw_final_pc3:
    add x22, x22, x3
    add x11, x9, #16, lsl #12
sw_load_pc4:
    ldr x0, [x11]
sw_consume_pc4:
    add x3, x0, x0
sw_overwrite_pc4:
    movz x3, #0x1004
sw_final_pc4:
    add x22, x22, x3
    add x11, x9, #20, lsl #12
sw_load_pc5:
    ldr x0, [x11]
sw_consume_pc5:
    add x3, x0, x0
sw_overwrite_pc5:
    movz x3, #0x1005
sw_final_pc5:
    add x22, x22, x3
    add x11, x9, #24, lsl #12
sw_load_pc6:
    ldr x0, [x11]
sw_consume_pc6:
    add x3, x0, x0
sw_overwrite_pc6:
    movz x3, #0x1006
sw_final_pc6:
    add x22, x22, x3
    add x11, x9, #28, lsl #12
sw_load_pc7:
    ldr x0, [x11]
sw_consume_pc7:
    add x3, x0, x0
sw_overwrite_pc7:
    movz x3, #0x1007
sw_final_pc7:
    add x22, x22, x3
    add x11, x9, #32, lsl #12
sw_load_pc8:
    ldr x0, [x11]
sw_consume_pc8:
    add x3, x0, x0
sw_overwrite_pc8:
    movz x3, #0x1008
sw_final_pc8:
    add x22, x22, x3
    add x11, x9, #36, lsl #12
sw_load_pc9:
    ldr x0, [x11]
sw_consume_pc9:
    add x3, x0, x0
sw_overwrite_pc9:
    movz x3, #0x1009
sw_final_pc9:
    add x22, x22, x3
    add x11, x9, #40, lsl #12
sw_load_pc10:
    ldr x0, [x11]
sw_consume_pc10:
    add x3, x0, x0
sw_overwrite_pc10:
    movz x3, #0x100a
sw_final_pc10:
    add x22, x22, x3
    add x11, x9, #44, lsl #12
sw_load_pc11:
    ldr x0, [x11]
sw_consume_pc11:
    add x3, x0, x0
sw_overwrite_pc11:
    movz x3, #0x100b
sw_final_pc11:
    add x22, x22, x3
    add x11, x9, #48, lsl #12
sw_load_pc12:
    ldr x0, [x11]
sw_consume_pc12:
    add x3, x0, x0
sw_overwrite_pc12:
    movz x3, #0x100c
sw_final_pc12:
    add x22, x22, x3
    add x11, x9, #52, lsl #12
sw_load_pc13:
    ldr x0, [x11]
sw_consume_pc13:
    add x3, x0, x0
sw_overwrite_pc13:
    movz x3, #0x100d
sw_final_pc13:
    add x22, x22, x3
    add x11, x9, #56, lsl #12
sw_load_pc14:
    ldr x0, [x11]
sw_consume_pc14:
    add x3, x0, x0
sw_overwrite_pc14:
    movz x3, #0x100e
sw_final_pc14:
    add x22, x22, x3
    add x11, x9, #60, lsl #12
sw_load_pc15:
    ldr x0, [x11]
sw_consume_pc15:
    add x3, x0, x0
sw_overwrite_pc15:
    movz x3, #0x100f
sw_final_pc15:
    add x22, x22, x3
    add x11, x9, #64, lsl #12
sw_load_pc16:
    ldr x0, [x11]
sw_consume_pc16:
    add x3, x0, x0
sw_overwrite_pc16:
    movz x3, #0x1010
sw_final_pc16:
    add x22, x22, x3
    mov x0, x22
    bl cfi_print
    mov x0, #0
    mov x8, #93
    svc #0
.section .bss
.balign 4096
D0:
    .skip 278528
COLD:
    .skip 278528

.section .bss
.balign 64
outbuf: .skip 256
