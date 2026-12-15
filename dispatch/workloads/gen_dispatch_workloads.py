#!/usr/bin/env python3
'''Generate the 15 DISP workload assembly sources (AArch64 SE, raw syscalls).
target_op is the one static instruction the Dispatch injector gates on.
'''
import os
OUT = os.path.join(os.path.dirname(__file__), 'src')
os.makedirs(OUT, exist_ok=True)

COMMON = '''
.arch armv8-a
.text
.global _start

// print_res: write "RESULT=0x" + 16 lowercase hex digits + newline
print_res:
    sub sp, sp, #64
    mov x9, sp
    mov w5, #82
    strb w5, [x9], #1
    mov w5, #69
    strb w5, [x9], #1
    mov w5, #83
    strb w5, [x9], #1
    mov w5, #85
    strb w5, [x9], #1
    mov w5, #76
    strb w5, [x9], #1
    mov w5, #84
    strb w5, [x9], #1
    mov w5, #61
    strb w5, [x9], #1
    mov w5, #48
    strb w5, [x9], #1
    mov w5, #120
    strb w5, [x9], #1
    mov x6, #60
1:
    lsr x5, x0, x6
    and x5, x5, #15
    cmp x5, #9
    add x5, x5, #48
    b.ls 2f
    add x5, x5, #39
2:
    strb w5, [x9], #1
    subs x6, x6, #4
    b.ge 1b
    mov w5, #10
    strb w5, [x9], #1
    mov x2, x9
    mov x3, sp
    sub x2, x2, x3
    mov x0, #1
    mov x1, sp
    mov x8, #64
    svc #0
    add sp, sp, #64
    ret

_start:
'''

TAIL = '''
    mov x0, #0
    mov x8, #93
    svc #0
'''

# ---- IntAlu target bodies (M001 and M003) ----
B = {}

B['M001_C01'] = '''
    mov x11, #11
    mov x12, #3
    mov x21, #0
    mov x22, #16
1:
target_op:
    add x10, x11, x12
    add x21, x21, x10
    subs x22, x22, #1
    b.ne 1b
    add x21, x21, #7
    mov x0, x21
    bl print_res
'''

B['M001_C02'] = '''
    mov x23, #50
    mov x24, #26
    add x11, x23, #9
    sub x12, x24, #9
    mov x21, #0
    mov x22, #16
1:
target_op:
    sub x10, x11, x12
    add x21, x21, x10
    subs x22, x22, #1
    b.ne 1b
    add x21, x21, #7
    mov x0, x21
    bl print_res
'''

B['M001_C03'] = '''
    mov x11, #64
    mov x12, #11
    mov x21, #0
    mov x22, #16
1:
target_op:
    eor x10, x11, x12
    mov x10, #0
    add x21, x21, x10
    subs x22, x22, #1
    b.ne 1b
    add x21, x21, #7
    mov x0, x21
    bl print_res
'''

B['M001_C04'] = '''
    mov x11, #80
    mov x12, #16
    mov x21, #0
    mov x22, #16
1:
target_op:
    add x10, x11, x12
    add x13, x10, #3
    lsl x14, x13, #1
    add x21, x21, x14
    subs x22, x22, #1
    b.ne 1b
    add x21, x21, #7
    mov x0, x21
    bl print_res
'''

B['M001_C05'] = '''
    mov x11, #64
    mov x12, #11
    mov x21, #0
    mov x22, #16
    mov x25, #0
1:
    cmp x25, #0
    b.eq 2f
target_op:
    eor x10, x11, x12
    add x21, x21, x10
2:
    mov x25, #1
    subs x22, x22, #1
    b.ne 1b
    add x21, x21, #7
    mov x0, x21
    bl print_res
'''

B['M003_C01'] = '''
    mov x11, #13
    mov x12, #5
    mov x21, #0
    mov x22, #16
1:
target_op:
    add x10, x11, x12
    add x21, x21, x10
    subs x22, x22, #1
    b.ne 1b
    add x21, x21, #7
    mov x0, x21
    bl print_res
'''

B['M003_C02'] = '''
    mov x23, #70
    mov x24, #19
    add x11, x23, #0
    add x12, x24, #0
    mov x21, #0
    mov x22, #16
1:
target_op:
    sub x10, x11, x12
    add x21, x21, x10
    subs x22, x22, #1
    b.ne 1b
    add x21, x21, #7
    mov x0, x21
    bl print_res
'''

B['M003_C03'] = '''
    mov x11, #13
    mov x12, #5
    mov x21, #0
    mov x22, #16
1:
target_op:
    add x10, x11, x12
    mov x10, #0
    add x21, x21, x10
    subs x22, x22, #1
    b.ne 1b
    add x21, x21, #7
    mov x0, x21
    bl print_res
'''

B['M003_C04'] = '''
    mov x11, #27
    mov x12, #4
    mov x21, #0
    mov x22, #16
1:
target_op:
    add x10, x11, x12
    add x13, x10, #3
    lsl x14, x13, #1
    add x21, x21, x14
    subs x22, x22, #1
    b.ne 1b
    add x21, x21, #7
    mov x0, x21
    bl print_res
'''

B['M003_C05'] = '''
    mov x11, #80
    mov x12, #16
    mov x21, #0
    mov x22, #16
    mov x25, #0
1:
    cmp x25, #0
    b.eq 2f
target_op:
    add x10, x11, x12
    add x21, x21, x10
2:
    mov x25, #1
    subs x22, x22, #1
    b.ne 1b
    add x21, x21, #7
    mov x0, x21
    bl print_res
'''

# ---- Load target bodies (M002) ----
B['M002_C01'] = '''
    adr x20, array
    mov x21, #0
    mov x22, #16
1:
target_op:
    ldr x10, [x20]
    add x21, x21, x10
    subs x22, x22, #1
    b.ne 1b
    add x21, x21, #7
    mov x0, x21
    bl print_res
'''
B['M002_C02'] = '''
    adr x20, array
    add x20, x20, #8
    mov x21, #0
    mov x22, #16
1:
target_op:
    ldr x10, [x20]
    add x21, x21, x10
    subs x22, x22, #1
    b.ne 1b
    add x21, x21, #7
    mov x0, x21
    bl print_res
'''
B['M002_C03'] = '''
    adr x20, array
    mov x21, #0
    mov x22, #16
1:
target_op:
    ldr x10, [x20]
    mov x10, #0
    add x21, x21, x10
    subs x22, x22, #1
    b.ne 1b
    add x21, x21, #7
    mov x0, x21
    bl print_res
'''
B['M002_C04'] = '''
    adr x20, array
    mov x21, #0
    mov x22, #16
1:
target_op:
    ldr x10, [x20]
    add x13, x10, #3
    lsl x14, x13, #1
    add x21, x21, x14
    subs x22, x22, #1
    b.ne 1b
    add x21, x21, #7
    mov x0, x21
    bl print_res
'''
B['M002_C05'] = '''
    adr x20, array
    mov x21, #0
    mov x22, #16
    mov x25, #0
1:
    cmp x25, #0
    b.eq 2f
target_op:
    ldr x10, [x20]
    add x21, x21, x10
2:
    mov x25, #1
    subs x22, x22, #1
    b.ne 1b
    add x21, x21, #7
    mov x0, x21
    bl print_res
'''

DATA = '''
.data
.align 3
array:
    .quad 17, 27, 37, 47, 57, 67
'''

for key, body in B.items():
    txt = COMMON + body + TAIL
    if key.startswith('M002'):
        txt += DATA
    fn = os.path.join(OUT, key + '.S')
    with open(fn, 'w') as f:
        f.write(txt)
    print('wrote', fn)
