.arch armv8-a
.text
.global _start
_start:
	bl ifu_run
	bl ifu_print_mem
ifu_run:
	ldr x12, =ifu_output
	ldr x1, =0xCAFE
	mov x20,#16
	mov x21,#1
	b ifu_a_segment
ifu_roi_start:
.balign 64
ifu_a_segment:
	nop
	nop
	nop
	nop
	ifu_a_target_pc: movz w0,#4100
	str x0,[x12]
	b ifu_target_pc
.balign 64
ifu_b_segment:
	nop
	nop
	nop
	nop
	ifu_target_pc: movz w0,#8196
	add w0,w0,#3
	add w0,w0,#4
	str x0,[x12,#8]
	add x12,x12,#16
	ifu_iter_pc: sub x20,x20,#1
	cbnz x20, ifu_a_segment
	ret
ifu_roi_end:
.section .rodata
.global ifu_context
ifu_context: .asciz "IFU-M002-C04"
.ltorg
