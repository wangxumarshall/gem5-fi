.arch armv8-a
.text
.global _start
_start:
	bl ifu_run
	bl ifu_print_mem
ifu_run:
	ldr x12, =ifu_output
	mov x20,#16
	b ifu_target_pc
ifu_roi_start:
.balign 64
ifu_seg:
	nop
	nop
	ifu_donor_pc: movz w0,#16644
	nop
	nop
	nop
	nop
	ifu_target_pc: movz w0,#12548
	add w0,w0,#3
	add w0,w0,#4
	str x0,[x12]
	add x12,x12,#16
	ifu_iter_pc: sub x20,x20,#1
	cbnz x20, ifu_target_pc
	ret
ifu_roi_end:
.section .rodata
.global ifu_context
ifu_context: .asciz "IFU-M003-C04"
.ltorg
