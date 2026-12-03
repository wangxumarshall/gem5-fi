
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
store_pc0:
    str x1, [x9, #0]
    ldr x2, =0x2000
store2_pc0:
    str x2, [x9, #8]
    ldr x1, =0x1001
store_pc1:
    str x1, [x9, #16384]
    ldr x2, =0x2001
store2_pc1:
    str x2, [x9, #16392]
    ldr x1, =0x1002
    add x11, x9, #8, lsl #12
store_pc2:
    str x1, [x11]
    ldr x2, =0x2002
    add x11, x9, #8, lsl #12
    add x11, x11, #8
store2_pc2:
    str x2, [x11]
    ldr x1, =0x1003
    add x11, x9, #12, lsl #12
store_pc3:
    str x1, [x11]
    ldr x2, =0x2003
    add x11, x9, #12, lsl #12
    add x11, x11, #8
store2_pc3:
    str x2, [x11]
    ldr x1, =0x1004
    add x11, x9, #16, lsl #12
store_pc4:
    str x1, [x11]
    ldr x2, =0x2004
    add x11, x9, #16, lsl #12
    add x11, x11, #8
store2_pc4:
    str x2, [x11]
    ldr x1, =0x1005
    add x11, x9, #20, lsl #12
store_pc5:
    str x1, [x11]
    ldr x2, =0x2005
    add x11, x9, #20, lsl #12
    add x11, x11, #8
store2_pc5:
    str x2, [x11]
    ldr x1, =0x1006
    add x11, x9, #24, lsl #12
store_pc6:
    str x1, [x11]
    ldr x2, =0x2006
    add x11, x9, #24, lsl #12
    add x11, x11, #8
store2_pc6:
    str x2, [x11]
    ldr x1, =0x1007
    add x11, x9, #28, lsl #12
store_pc7:
    str x1, [x11]
    ldr x2, =0x2007
    add x11, x9, #28, lsl #12
    add x11, x11, #8
store2_pc7:
    str x2, [x11]
    ldr x1, =0x1008
    add x11, x9, #32, lsl #12
store_pc8:
    str x1, [x11]
    ldr x2, =0x2008
    add x11, x9, #32, lsl #12
    add x11, x11, #8
store2_pc8:
    str x2, [x11]
    ldr x1, =0x1009
    add x11, x9, #36, lsl #12
store_pc9:
    str x1, [x11]
    ldr x2, =0x2009
    add x11, x9, #36, lsl #12
    add x11, x11, #8
store2_pc9:
    str x2, [x11]
    ldr x1, =0x100a
    add x11, x9, #40, lsl #12
store_pc10:
    str x1, [x11]
    ldr x2, =0x200a
    add x11, x9, #40, lsl #12
    add x11, x11, #8
store2_pc10:
    str x2, [x11]
    ldr x1, =0x100b
    add x11, x9, #44, lsl #12
store_pc11:
    str x1, [x11]
    ldr x2, =0x200b
    add x11, x9, #44, lsl #12
    add x11, x11, #8
store2_pc11:
    str x2, [x11]
    ldr x1, =0x100c
    add x11, x9, #48, lsl #12
store_pc12:
    str x1, [x11]
    ldr x2, =0x200c
    add x11, x9, #48, lsl #12
    add x11, x11, #8
store2_pc12:
    str x2, [x11]
    ldr x1, =0x100d
    add x11, x9, #52, lsl #12
store_pc13:
    str x1, [x11]
    ldr x2, =0x200d
    add x11, x9, #52, lsl #12
    add x11, x11, #8
store2_pc13:
    str x2, [x11]
    ldr x1, =0x100e
    add x11, x9, #56, lsl #12
store_pc14:
    str x1, [x11]
    ldr x2, =0x200e
    add x11, x9, #56, lsl #12
    add x11, x11, #8
store2_pc14:
    str x2, [x11]
    ldr x1, =0x100f
    add x11, x9, #60, lsl #12
store_pc15:
    str x1, [x11]
    ldr x2, =0x200f
    add x11, x9, #60, lsl #12
    add x11, x11, #8
store2_pc15:
    str x2, [x11]
    ldr x1, =0x1010
    add x11, x9, #64, lsl #12
store_pc16:
    str x1, [x11]
    ldr x2, =0x2010
    add x11, x9, #64, lsl #12
    add x11, x11, #8
store2_pc16:
    str x2, [x11]
    ldr x1, [x10, #0]
    ldr x1, [x10, #16384]
    add x11, x10, #8, lsl #12
    ldr x1, [x11]
    add x11, x10, #12, lsl #12
    ldr x1, [x11]
    add x11, x10, #16, lsl #12
    ldr x1, [x11]
    add x11, x10, #20, lsl #12
    ldr x1, [x11]
    add x11, x10, #24, lsl #12
    ldr x1, [x11]
    add x11, x10, #28, lsl #12
    ldr x1, [x11]
    add x11, x10, #32, lsl #12
    ldr x1, [x11]
    add x11, x10, #36, lsl #12
    ldr x1, [x11]
    add x11, x10, #40, lsl #12
    ldr x1, [x11]
    add x11, x10, #44, lsl #12
    ldr x1, [x11]
    add x11, x10, #48, lsl #12
    ldr x1, [x11]
    add x11, x10, #52, lsl #12
    ldr x1, [x11]
    add x11, x10, #56, lsl #12
    ldr x1, [x11]
    add x11, x10, #60, lsl #12
    ldr x1, [x11]
    add x11, x10, #64, lsl #12
    ldr x1, [x11]
cold_ldr0:
    ldr x0, [x9, #0]
cold_extra_pc0:
    ldr x2, [x9, #8]
cold_mix_pc0:
    add x0, x0, x2
cold_cons_pc0:
    add x22, x22, x0
cold_ldr1:
    ldr x0, [x9, #16384]
cold_extra_pc1:
    ldr x2, [x9, #16392]
cold_mix_pc1:
    add x0, x0, x2
cold_cons_pc1:
    add x22, x22, x0
    add x11, x9, #8, lsl #12
cold_ldr2:
    ldr x0, [x11]
    add x11, x9, #8, lsl #12
    add x11, x11, #8
cold_extra_pc2:
    ldr x2, [x11]
cold_mix_pc2:
    add x0, x0, x2
cold_cons_pc2:
    add x22, x22, x0
    add x11, x9, #12, lsl #12
cold_ldr3:
    ldr x0, [x11]
    add x11, x9, #12, lsl #12
    add x11, x11, #8
cold_extra_pc3:
    ldr x2, [x11]
cold_mix_pc3:
    add x0, x0, x2
cold_cons_pc3:
    add x22, x22, x0
    add x11, x9, #16, lsl #12
cold_ldr4:
    ldr x0, [x11]
    add x11, x9, #16, lsl #12
    add x11, x11, #8
cold_extra_pc4:
    ldr x2, [x11]
cold_mix_pc4:
    add x0, x0, x2
cold_cons_pc4:
    add x22, x22, x0
    add x11, x9, #20, lsl #12
cold_ldr5:
    ldr x0, [x11]
    add x11, x9, #20, lsl #12
    add x11, x11, #8
cold_extra_pc5:
    ldr x2, [x11]
cold_mix_pc5:
    add x0, x0, x2
cold_cons_pc5:
    add x22, x22, x0
    add x11, x9, #24, lsl #12
cold_ldr6:
    ldr x0, [x11]
    add x11, x9, #24, lsl #12
    add x11, x11, #8
cold_extra_pc6:
    ldr x2, [x11]
cold_mix_pc6:
    add x0, x0, x2
cold_cons_pc6:
    add x22, x22, x0
    add x11, x9, #28, lsl #12
cold_ldr7:
    ldr x0, [x11]
    add x11, x9, #28, lsl #12
    add x11, x11, #8
cold_extra_pc7:
    ldr x2, [x11]
cold_mix_pc7:
    add x0, x0, x2
cold_cons_pc7:
    add x22, x22, x0
    add x11, x9, #32, lsl #12
cold_ldr8:
    ldr x0, [x11]
    add x11, x9, #32, lsl #12
    add x11, x11, #8
cold_extra_pc8:
    ldr x2, [x11]
cold_mix_pc8:
    add x0, x0, x2
cold_cons_pc8:
    add x22, x22, x0
    add x11, x9, #36, lsl #12
cold_ldr9:
    ldr x0, [x11]
    add x11, x9, #36, lsl #12
    add x11, x11, #8
cold_extra_pc9:
    ldr x2, [x11]
cold_mix_pc9:
    add x0, x0, x2
cold_cons_pc9:
    add x22, x22, x0
    add x11, x9, #40, lsl #12
cold_ldr10:
    ldr x0, [x11]
    add x11, x9, #40, lsl #12
    add x11, x11, #8
cold_extra_pc10:
    ldr x2, [x11]
cold_mix_pc10:
    add x0, x0, x2
cold_cons_pc10:
    add x22, x22, x0
    add x11, x9, #44, lsl #12
cold_ldr11:
    ldr x0, [x11]
    add x11, x9, #44, lsl #12
    add x11, x11, #8
cold_extra_pc11:
    ldr x2, [x11]
cold_mix_pc11:
    add x0, x0, x2
cold_cons_pc11:
    add x22, x22, x0
    add x11, x9, #48, lsl #12
cold_ldr12:
    ldr x0, [x11]
    add x11, x9, #48, lsl #12
    add x11, x11, #8
cold_extra_pc12:
    ldr x2, [x11]
cold_mix_pc12:
    add x0, x0, x2
cold_cons_pc12:
    add x22, x22, x0
    add x11, x9, #52, lsl #12
cold_ldr13:
    ldr x0, [x11]
    add x11, x9, #52, lsl #12
    add x11, x11, #8
cold_extra_pc13:
    ldr x2, [x11]
cold_mix_pc13:
    add x0, x0, x2
cold_cons_pc13:
    add x22, x22, x0
    add x11, x9, #56, lsl #12
cold_ldr14:
    ldr x0, [x11]
    add x11, x9, #56, lsl #12
    add x11, x11, #8
cold_extra_pc14:
    ldr x2, [x11]
cold_mix_pc14:
    add x0, x0, x2
cold_cons_pc14:
    add x22, x22, x0
    add x11, x9, #60, lsl #12
cold_ldr15:
    ldr x0, [x11]
    add x11, x9, #60, lsl #12
    add x11, x11, #8
cold_extra_pc15:
    ldr x2, [x11]
cold_mix_pc15:
    add x0, x0, x2
cold_cons_pc15:
    add x22, x22, x0
    add x11, x9, #64, lsl #12
cold_ldr16:
    ldr x0, [x11]
    add x11, x9, #64, lsl #12
    add x11, x11, #8
cold_extra_pc16:
    ldr x2, [x11]
cold_mix_pc16:
    add x0, x0, x2
cold_cons_pc16:
    add x22, x22, x0
    mov x0, x22
    bl cfi_print
    mov x0, #0
    mov x8, #93
    svc #0
.section .bss
.balign 4096
D0:
    .skip 64
    .skip 278464
COLD:
    .skip 278528

.section .bss
.balign 64
outbuf: .skip 256
