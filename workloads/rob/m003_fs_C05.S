
.section .text
.global _start
_start:
    // set SP_EL3 (safe fallback during the EL3->EL1 drop)
    adrp x0, stack_top
    add  x0, x0, :lo12:stack_top
    msr  spsel, #1              // SP_EL3
    mov  sp, x0
    // SCR_EL3.RW=1 -> EL1 executes in AArch64 (NS stays 0 = secure EL1)
    mov  x0, #(1 << 10)
    msr  scr_el3, x0
    isb
    // SPSR_EL3 = EL1h (M=0b00101, DAIF unmasked)
    mov  x0, #5
    msr  spsr_el3, x0
    // ELR_EL3 = EL1 entry point
    adr  x0, el1_entry
    msr  elr_el3, x0
    isb
    eret

el1_entry:
    // Now at EL1h: set SP_EL1, install VBAR_EL1, unmask exceptions.
    adrp x0, stack_top
    add  x0, x0, :lo12:stack_top
    msr  spsel, #1              // SP_EL1
    mov  sp, x0
    adrp x0, vector_table
    add  x0, x0, :lo12:vector_table
    msr  vbar_el1, x0
    isb
    msr  daifclr, #0xf          // enable exceptions
    isb
    // reset counters
    adrp x1, count
    add  x1, x1, :lo12:count
    str  wzr, [x1]
    adrp x1, cont_count
    add  x1, x1, :lo12:cont_count
    str  wzr, [x1]
    adrp x1, marker
    add  x1, x1, :lo12:marker
    str  wzr, [x1]
    b    main_test

    .balign 2048
vector_table:
    b sync_handler              // 0x000 sync currentEL SP_EL0
    .balign 0x80
    b .                         // 0x080 irq
    .balign 0x80
    b .                         // 0x100 fiq
    .balign 0x80
    b .                         // 0x180 serror
    .balign 0x80
    b sync_handler              // 0x200 sync currentEL SP_ELx  <- BRK (EL1h)
    .balign 0x80
    b .                         // 0x280 irq
    .balign 0x80
    b .                         // 0x300 fiq
    .balign 0x80
    b .                         // 0x380 serror
    .balign 0x80
    b .                         // 0x400 sync lower EL AArch64
    .balign 0x80
    b .                         // 0x480 irq
    .balign 0x80
    b .                         // 0x500 fiq
    .balign 0x80
    b .                         // 0x580 serror
    .balign 0x80
    b .                         // 0x600 sync lower EL AArch32
    .balign 0x80
    b .                         // 0x680
    .balign 0x80
    b .                         // 0x700
    .balign 0x80
    b .                         // 0x780

// ---- synchronous handler (EL1h BRK) ----
sync_handler:
    // save EL1 trap context for dynamic evidence (last trap wins)
    mrs  x0, esr_el1
    adrp x1, esr_saved
    add  x1, x1, :lo12:esr_saved
    str  x0, [x1]
    mrs  x0, elr_el1
    adrp x1, elr_saved
    add  x1, x1, :lo12:elr_saved
    str  x0, [x1]
    mrs  x0, spsr_el1
    adrp x1, spsr_saved
    add  x1, x1, :lo12:spsr_saved
    str  x0, [x1]
    // increment handler count
    adrp x1, count
    add  x1, x1, :lo12:count
    ldr  w2, [x1]
    add  w2, w2, #1
    str  w2, [x1]
    // ELR_EL1 += 4 (skip the BRK)
    mrs  x0, elr_el1
    add  x0, x0, #4
    msr  elr_el1, x0
    isb
    eret

.text
main_test:
    mov  x10, #3
.Louter:
    mov  x9, #0
    mov  x11, #1
.Ltrain:
    add  x12, x11, #1
    add  x12, x12, #1
    add  x12, x12, #1
    add  x12, x12, #1
    add  x12, x12, #1
    add  x12, x12, #1
    add  x12, x12, #1
    add  x12, x12, #1
    add  x12, x12, #1
    add  x12, x12, #1
    add  x12, x12, #1
    add  x12, x12, #1
    cmp  x12, #12
    b.eq .Lgood
    add  x9, x9, #1
    cmp  x9, #64
    b.ne .Ltrain
    mov  x11, #0
    b    .Ltrain
.Lgood:
target_m003_c05:
    brk  #0x35
    adrp x1, cont_count
    add  x1, x1, :lo12:cont_count
    ldr  w2, [x1]
    add  w2, w2, #1
    str  w2, [x1]
    adrp x1, marker
    add  x1, x1, :lo12:marker
    mov  w2, #1
    str  w2, [x1]
    sub  x10, x10, #1
    cbnz x10, .Louter
    b    .Loutput_result

// ---- independent software Oracle (UART output) ----
.Loutput_result:
    ldr  x0, =robo_hdr
    bl   uart_puts
    ldr  x0, =robo_hc
    bl   uart_puts
    adrp x1, count
    add  x1, x1, :lo12:count
    ldr  x0, [x1]
    bl   print_dec
    ldr  x0, =robo_nl
    bl   uart_puts
    ldr  x0, =robo_cc
    bl   uart_puts
    adrp x1, cont_count
    add  x1, x1, :lo12:cont_count
    ldr  x0, [x1]
    bl   print_dec
    ldr  x0, =robo_nl
    bl   uart_puts
    ldr  x0, =robo_sig
    bl   uart_puts
    // result_signature = handler_count * 10 + continuation_count
    adrp x1, count
    add  x1, x1, :lo12:count
    ldr  x2, [x1]               // x2 = handler_count
    adrp x1, cont_count
    add  x1, x1, :lo12:cont_count
    ldr  x3, [x1]               // x3 = continuation_count
    mov  x4, #10
    mul  x0, x2, x4
    add  x0, x0, x3
    bl   print_dec
    ldr  x0, =robo_nl
    bl   uart_puts
    ldr  x0, =robo_el
    bl   uart_puts
    // current exception level = (CurrentEL >> 2) & 3
    mrs  x0, currentel
    lsr  x0, x0, #2
    and  x0, x0, #3
    bl   print_dec
    ldr  x0, =robo_nl
    bl   uart_puts
    ldr  x0, =robo_esr
    bl   uart_puts
    adrp x1, esr_saved
    add  x1, x1, :lo12:esr_saved
    ldr  x0, [x1]
    bl   print_dec
    ldr  x0, =robo_nl
    bl   uart_puts
    ldr  x0, =robo_elr
    bl   uart_puts
    adrp x1, elr_saved
    add  x1, x1, :lo12:elr_saved
    ldr  x0, [x1]
    bl   print_dec
    ldr  x0, =robo_nl
    bl   uart_puts
    ldr  x0, =robo_spsr
    bl   uart_puts
    adrp x1, spsr_saved
    add  x1, x1, :lo12:spsr_saved
    ldr  x0, [x1]
    bl   print_dec
    ldr  x0, =robo_nl
    bl   uart_puts
    ldr  x0, =robo_end
    bl   uart_puts
    b    .Ldone

.Ldone:
    ldr  x1, =0x1c090000
1:  ldr  w2, [x1, #0x18]
    tst  w2, #(1 << 5)
    b.ne 1b
    mov  w2, #0x04
    str  w2, [x1]
    wfe
    b    .Ldone

// ---- UART helpers (PL011 UART0 @ 0x1c090000) ----
// uart_putc(w0 = char): blocking write
uart_putc:
    ldr  x1, =0x1c090000
1:  ldr  w2, [x1, #0x18]        // FR
    tst  w2, #(1 << 5)          // TXFF
    b.ne 1b
    str  w0, [x1]               // DR
    ret

// uart_puts(x0 = NUL-terminated string)
uart_puts:
    stp  x29, x30, [sp, #-16]!
    mov  x29, sp
    mov  x3, x0
1:  ldrb w0, [x3], #1
    cbz  w0, 2f
    bl   uart_putc
    b    1b
2:  ldp  x29, x30, [sp], #16
    ret

// print_dec(x0 = unsigned value): print decimal to UART
print_dec:
    stp  x29, x30, [sp, #-16]!
    mov  x29, sp
    adrp x1, numbuf
    add  x1, x1, :lo12:numbuf
    add  x3, x1, #24
    mov  x4, x3
    mov  x6, x0
1:  mov  x7, #10
    udiv x8, x6, x7
    msub x9, x8, x7, x6          // x9 = x6 % 10
    add  w9, w9, #'0'
    strb w9, [x4, #-1]!
    mov  x6, x8
    cbnz x6, 1b
2:  ldrb w0, [x4], #1
    bl   uart_putc
    cmp  x4, x3
    b.lo 2b
    ldp  x29, x30, [sp], #16
    ret

.section .rodata
robo_hdr: .asciz "ROB_M003_RESULT\n"
robo_hc:  .asciz "handler_count="
robo_cc:  .asciz "continuation_count="
robo_sig: .asciz "result_signature="
robo_el:  .asciz "current_el="
robo_esr: .asciz "esr="
robo_elr: .asciz "elr="
robo_spsr:.asciz "spsr="
robo_end: .asciz "ROB_M003_END\n"
robo_nl:  .asciz "\n"

.section .bss
    .balign 8
count:      .skip 8
cont_count: .skip 8
marker:     .skip 8
esr_saved:  .skip 8
elr_saved:  .skip 8
spsr_saved: .skip 8
numbuf:     .skip 64
stack:      .skip 4096
stack_top:
