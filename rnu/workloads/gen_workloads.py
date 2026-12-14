#!/usr/bin/env python3
"""Generate the 20 RNU workload assembly sources (AArch64 SE, raw syscalls)."""
import os

OUT = os.path.join(os.path.dirname(__file__), "src")

COMMON = r"""
.arch armv8-a
.text
.global _start

// print_hex: x0 = value, writes 16 lowercase hex digits + newline.
print_hex:
    sub sp, sp, #32
    mov x1, sp
    mov x6, #60
1:
    lsr x5, x0, x6
    and x5, x5, #15
    cmp x5, #9
    add x5, x5, #48
    b.ls 2f
    add x5, x5, #39
2:
    strb w5, [x1], #1
    subs x6, x6, #4
    b.ge 1b
    mov w5, #10
    strb w5, [x1], #1
    mov x0, #1
    mov x1, sp
    mov x2, #17
    mov x8, #64
    svc #0
    add sp, sp, #32
    ret

_start:
"""

TAIL = r"""
    mov x0, #0
    mov x8, #93
    svc #0
"""

# ---------- M001: rnu_src_swap ----------
M001 = {
"C01": r"""
    mov x11, #23
    mov x12, #7
    mov x21, #0
    mov x20, #16
1:
target_sub:
    sub x10, x11, x12
    add x21, x21, x10
    subs x20, x20, #1
    b.ne 1b
    mov x0, x21
    bl print_hex
""",
"C02": r"""
    mov x11, #20
    add x11, x11, #3
    mov x12, #3
    add x12, x12, #4
    mov x21, #0
    mov x20, #16
1:
target_sub:
    sub x10, x11, x12
    add x21, x21, x10
    subs x20, x20, #1
    b.ne 1b
    mov x0, x21
    bl print_hex
""",
"C03": r"""
    mov x11, #23
    mov x12, #7
    mov x21, #0
    mov x20, #16
1:
target_sub:
    sub x10, x11, x12
    mov x10, #0
    add x21, x21, x10
    subs x20, x20, #1
    b.ne 1b
    mov x0, x21
    bl print_hex
""",
"C04": r"""
    mov x11, #23
    mov x12, #7
    mov x21, #0
    mov x20, #16
1:
target_sub:
    sub x10, x11, x12
    add x13, x10, #3
    add x14, x13, #5
    add x21, x21, x14
    subs x20, x20, #1
    b.ne 1b
    mov x0, x21
    bl print_hex
""",
"C05": r"""
    mov x11, #23
    mov x12, #7
    mov x21, #0
    mov x20, #72
1:
    and x9, x20, #1
    add x9, x9, #0
    add x9, x9, #0
    add x9, x9, #0
    add x9, x9, #0
    add x9, x9, #0
    add x9, x9, #0
    add x9, x9, #0
    add x9, x9, #0
    add x9, x9, #0
    add x9, x9, #0
    add x9, x9, #0
    add x9, x9, #0
m4_branch:
    cbnz x9, 2f
    b 3f
2:
target_sub:
    sub x10, x11, x12
    add x21, x21, x10
3:
    subs x20, x20, #1
    b.ne 1b
    mov x0, x21
    bl print_hex
""",
}

# ---------- M002: rnu_rat_publish ----------
M002 = {
"C01": r"""
    mov x19, #121
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    mov x21, #0
    mov x22, #0
    mov x20, #16
1:
    b 4f
.p2align 4
4:
m2_producer:
    mov x11, #23
m2_consumer:
    add x10, x11, #7
    add x21, x21, x10
    add x22, x22, x11
    subs x20, x20, #1
    b.ne 1b
    mov x0, x21
    bl print_hex
    mov x0, x22
    bl print_hex
""",
"C02": r"""
    mov x19, #131
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    mov x21, #0
    mov x22, #0
    mov x20, #16
    mov x11, #28
1:
    b 4f
.p2align 4
4:
m2_producer:
    add x11, x11, #3
m2_consumer:
    add x10, x11, #7
    add x21, x21, x10
    add x22, x22, x11
    subs x20, x20, #1
    b.ne 1b
    mov x0, x21
    bl print_hex
    mov x0, x22
    bl print_hex
""",
"C03": r"""
    mov x19, #138
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    mov x21, #0
    mov x22, #0
    mov x20, #16
1:
    b 4f
.p2align 4
4:
m2_producer:
    mov x11, #41
m2_consumer:
    add x10, x11, #7
    mov x10, #0
    add x21, x21, x10
    add x22, x22, x11
    subs x20, x20, #1
    b.ne 1b
    mov x0, x21
    bl print_hex
    mov x0, x22
    bl print_hex
""",
"C04": r"""
    mov x19, #148
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    mov x21, #0
    mov x22, #0
    mov x20, #16
1:
    b 4f
.p2align 4
4:
m2_producer:
    mov x11, #48
m2_consumer:
    add x10, x11, #7
    add x12, x10, #3
    add x13, x12, #5
    add x21, x21, x13
    add x22, x22, x11
    subs x20, x20, #1
    b.ne 1b
    mov x0, x21
    bl print_hex
    mov x0, x22
    bl print_hex
""",
"C05": r"""
    mov x19, #159
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    mov x21, #0
    mov x22, #0
    mov x20, #24
1:
    and x9, x20, #1
    add x9, x9, #0
    add x9, x9, #0
    add x9, x9, #0
    add x9, x9, #0
    add x9, x9, #0
    add x9, x9, #0
    add x9, x9, #0
    add x9, x9, #0
    add x9, x9, #0
    add x9, x9, #0
    add x9, x9, #0
    add x9, x9, #0
m4_branch:
    cbnz x9, 2f
    b 3f
2:
.p2align 4
m2_producer:
    mov x11, #57
m2_consumer:
    add x10, x11, #7
    add x21, x21, x10
    add x22, x22, x11
3:
    subs x20, x20, #1
    b.ne 1b
    mov x0, x21
    bl print_hex
    mov x0, x22
    bl print_hex
""",
}
# ---------- M003: rnu_release_delay ----------
M003 = {
"C01": r"""
    mov x11, #41
    mov x21, #0
    mov x20, #16
1:
    mov x11, #53
    add x21, x21, x11
    subs x20, x20, #1
    b.ne 1b
    mov x0, x21
    bl print_hex
""",
"C02": r"""
    mov x21, #0
    mov x20, #16
1:
    mov x11, #41
    mov x11, #67
    add x21, x21, x11
    subs x20, x20, #1
    b.ne 1b
    mov x0, x21
    bl print_hex
""",
"C03": r"""
    mov x21, #0
    mov x20, #16
1:
    mov x11, #79
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    add x21, x21, x11
    subs x20, x20, #1
    b.ne 1b
    mov x0, x21
    bl print_hex
""",
"C04": r"""
    mov x21, #0
    mov x20, #16
1:
    mov x11, #91
    mov x0, #1
    mov x1, #2
    mov x2, #3
    mov x3, #4
    mov x4, #5
    mov x5, #6
    mov x6, #7
    mov x7, #8
    mov x8, #9
    mov x12, #10
    mov x13, #11
    mov x14, #12
    mov x15, #13
    mov x16, #14
    mov x17, #15
    mov x18, #16
    mov x22, #17
    mov x23, #18
    mov x24, #19
    mov x25, #20
    add x21, x21, x11
    subs x20, x20, #1
    b.ne 1b
    mov x0, x21
    bl print_hex
""",
"C05": r"""
    mov x21, #0
    mov x20, #16
1:
    cbnz x20, 2f
    b 3f
2:
    mov x11, #103
    add x21, x21, x11
3:
    subs x20, x20, #1
    b.ne 1b
    mov x0, x21
    bl print_hex
""",
}

# ---------- M004: rnu_spec_rollback ----------
DELAY = "\n".join(["    add x9, x9, #0" for _ in range(4)])

M004 = {
"C01": r"""
    mov x21, #0
    mov x20, #72
1:
m4_reset:
    mov x11, #101
    cmp x20, #64
    b.hi 2f
    sub x10, x20, #1
    and x10, x10, #63
    mov x9, #0xF10B
    movk x9, #0xC5A2, lsl #16
    movk x9, #0x9D6A, lsl #32
    movk x9, #0xE7B3, lsl #48
    lsr x9, x9, x10
    and x9, x9, #1
""" + DELAY + r"""
m4_branch:
    cbnz x9, 2f
    b 3f
2:
m4_wrong_writer:
    mov x11, #201
    nop
    nop
    b 3f
3:
m4_correct_consumer:
    add x10, x11, #7
    add x21, x21, x10
    subs x20, x20, #1
    b.ne 1b
    mov x0, x21
    bl print_hex
""",
"C02": r"""
    mov x21, #0
    mov x20, #72
1:
m4_reset:
    mov x11, #102
    cmp x20, #64
    b.hi 2f
    sub x10, x20, #1
    and x10, x10, #63
    mov x9, #0xF10B
    movk x9, #0xC5A2, lsl #16
    movk x9, #0x9D6A, lsl #32
    movk x9, #0xE7B3, lsl #48
    lsr x9, x9, x10
    and x9, x9, #1
""" + DELAY + r"""
m4_branch:
    cbnz x9, 2f
    b 3f
2:
m4_wrong_writer:
    mov x11, #202
    nop
    nop
    b 3f
3:
m4_correct_consumer:
    add x10, x11, #7
    add x21, x21, x10
    subs x20, x20, #1
    b.ne 1b
    mov x0, x21
    bl print_hex
""",
"C03": r"""
    mov x21, #0
    mov x20, #72
1:
m4_reset:
    mov x11, #103
    cmp x20, #64
    b.hi 2f
    sub x10, x20, #1
    and x10, x10, #63
    mov x9, #0xF10B
    movk x9, #0xC5A2, lsl #16
    movk x9, #0x9D6A, lsl #32
    movk x9, #0xE7B3, lsl #48
    lsr x9, x9, x10
    and x9, x9, #1
""" + DELAY + r"""
m4_branch:
    cbnz x9, 2f
    b 3f
2:
m4_wrong_writer:
    mov x11, #203
    nop
    b 3f
3:
m4_correct_consumer:
    add x10, x11, #7
    mov x21, x10
    subs x20, x20, #1
    b.ne 1b
    mov x0, x21
    bl print_hex
""",
"C04": r"""
    mov x21, #0
    mov x20, #72
1:
m4_reset:
    mov x11, #104
    cmp x20, #64
    b.hi 2f
    sub x10, x20, #1
    and x10, x10, #63
    mov x9, #0xF10B
    movk x9, #0xC5A2, lsl #16
    movk x9, #0x9D6A, lsl #32
    movk x9, #0xE7B3, lsl #48
    lsr x9, x9, x10
    and x9, x9, #1
""" + DELAY + r"""
m4_branch:
    cbnz x9, 2f
    b 3f
2:
m4_wrong_writer:
    mov x11, #204
    nop
    nop
    b 3f
3:
m4_correct_consumer:
    add x10, x11, #7
    add x12, x10, #3
    add x13, x12, #5
    add x21, x21, x13
    subs x20, x20, #1
    b.ne 1b
    mov x0, x21
    bl print_hex
""",
"C05": r"""
    mov x21, #0
    mov x20, #88
1:
m4_reset:
    mov x11, #105
    cmp x20, #64
    b.hi 2f
    sub x10, x20, #1
    and x10, x10, #63
    mov x9, #0xF10B
    movk x9, #0xC5A2, lsl #16
    movk x9, #0x9D6A, lsl #32
    movk x9, #0xE7B3, lsl #48
    lsr x9, x9, x10
    and x9, x9, #1
""" + DELAY + r"""
m4_branch:
    cbnz x9, 2f
    b 3f
2:
m4_wrong_writer:
    mov x11, #205
    nop
    nop
    nop
    nop
    b 3f
3:
m4_correct_consumer:
    add x10, x11, #7
    add x21, x21, x10
    subs x20, x20, #1
    b.ne 1b
    mov x0, x21
    bl print_hex
""",
}

def main():
    os.makedirs(OUT, exist_ok=True)
    table = [("M001", "rnu_src_swap", M001),
             ("M002", "rnu_rat_publish", M002),
             ("M003", "rnu_release_delay", M003),
             ("M004", "rnu_spec_rollback", M004)]
    n = 0
    for model, name, ctxs in table:
        for ctx in sorted(ctxs):
            path = os.path.join(OUT, f"{name}_{ctx}.S")
            with open(path, "w") as f:
                f.write(COMMON + ctxs[ctx] + TAIL)
            n += 1
    print(f"wrote {n} assembly files to {OUT}")

if __name__ == "__main__":
    main()
