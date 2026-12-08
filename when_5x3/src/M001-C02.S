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
	ifu_target_pc: add w3,w3,#0
	ifu_victim_pc: add w5,w5,#17
	ifu_consumer_pc: add w5,w5,#7
	str x5,[x12]
	str x1,[x12,#8]
	add x12,x12,#16
	ifu_iter_pc: sub x20,x20,#1
	cbnz x20, .Lprep
	ret
ifu_roi_end:
.Lprep: movz w5,#31
	b ifu_target_pc
.section .rodata
.global ifu_context
ifu_context: .asciz "IFU-M001-C02"
.ltorg
