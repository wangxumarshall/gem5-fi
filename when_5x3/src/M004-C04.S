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
	b .Lprep
ifu_roi_start:
.balign 64
ifu_seg:
	nop
	nop
	nop
	nop
	ifu_target_pc: add w0,w0,#18
	ifu_consumer_pc: add w0,w0,#7
	add w0,w0,#3
	add w0,w0,#4
	str x0,[x12]
	str x1,[x12,#8]
	add x12,x12,#16
	ifu_iter_pc: sub x20,x20,#1
	cbnz x20, .Lprep
	ret
ifu_roi_end:
.Lprep: movz w0,#44
	b ifu_target_pc
.section .rodata
.global ifu_context
ifu_context: .asciz "IFU-M004-C04"
.ltorg
