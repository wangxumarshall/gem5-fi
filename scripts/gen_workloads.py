#!/usr/bin/env python3
# gen_workloads.py — generate + assemble the ROB experiment AArch64 SE workloads
# (ROB-W01 rob_done_add / ROB-W02 rob_commit_x0_exit / ROB-W04 rob_redirect_landing
#  / ROB-W05 rob_squash_marker), one static ELF per (model, context).
#
# Oracle convention (uniform, captured from gem5 structured exit event + stdout):
#   * each workload prints "RESULT=<u64>\n" to stdout via write(2) syscall, then
#     exits with the RESULT value (&0xff) via exit(93) syscall.
#   * the target instruction of each context is a labelled instruction
#     (target_<model>_<ctx>) whose PC is recovered from the symbol table.
#
# M003 (rob_brk_el1) is a FullSystem/EL1 workload and is generated separately.
import os, subprocess, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUTDIR = os.path.join(ROOT, "workloads", "rob")

# ---------------------------------------------------------------- common asm
# Epilogue: x5 = RESULT. Prints "RESULT=<decimal>\n" then exits with x5 & 0xff.
EPILOGUE = r"""
.section .text
// _print_result: x5 = result
_print_result:
    adrp x1, outbuf
    add  x1, x1, :lo12:outbuf
    mov  w2, #'R'; strb w2, [x1], #1
    mov  w2, #'E'; strb w2, [x1], #1
    mov  w2, #'S'; strb w2, [x1], #1
    mov  w2, #'U'; strb w2, [x1], #1
    mov  w2, #'L'; strb w2, [x1], #1
    mov  w2, #'T'; strb w2, [x1], #1
    mov  w2, #'='; strb w2, [x1], #1
    add  x3, x1, #24
    mov  x4, x3
    mov  x6, x5
.Ldigit:
    mov  x7, #10
    udiv x8, x6, x7
    msub x9, x8, x7, x6
    add  w9, w9, #'0'
    strb w9, [x4, #-1]!
    mov  x6, x8
    cbnz x6, .Ldigit
.Lcopy:
    ldrb w9, [x4], #1
    strb w9, [x1], #1
    cmp  x4, x3
    b.lo .Lcopy
    mov  w2, #'\n'
    strb w2, [x1]
    adrp x0, outbuf
    add  x0, x0, :lo12:outbuf
    sub  x2, x1, x0
    add  x2, x2, #1
    mov  x1, x0
    mov  x0, #1
    mov  x8, #64
    svc  #0
    mov  x0, x5
    and  x0, x0, #0xff
    mov  x8, #93
    svc  #0
    b .   // unreachable
.section .bss
    .balign 8
outbuf:
    .skip 128
"""

PROLOGUE = ".section .text\n.global _start\n_start:\n"

def asm_file(model, ctx, body, epilogue=EPILOGUE):
    return (PROLOGUE + body + "\n" + epilogue).rstrip() + "\n"

# ---------------------------------------------------------------- M001 (rob_done_add)
def m001(c01_A, c01_B):
    return {
        "C01": f"""
    mov x10, #5
.Lc01:
    mov x1, #{c01_A}
    mov x2, #{c01_B}
target_m001_c01:
    add x3, x1, x2
    add x5, x3, #7
    sub x10, x10, #1
    cbnz x10, .Lc01
    b _print_result
""",
        "C02": """
    mov x10, #5
.Lc02:
    mov x1, #33
    mov x2, #44
target_m001_c02:
    add x3, x1, x2
    add x5, x3, #7
    sub x10, x10, #1
    cbnz x10, .Lc02
    b _print_result
""",
        "C03": """
    mov x10, #5
.Lc03:
    mov x1, #61
    mov x2, #5
target_m001_c03:
    add x3, x1, x2
    add x5, x3, #1
    add x5, x2, #7
    sub x10, x10, #1
    cbnz x10, .Lc03
    b _print_result
""",
        "C04": """
    mov x10, #5
.Lc04:
    mov x1, #77
    mov x2, #19
target_m001_c04:
    add x3, x1, x2
    add x4, x3, #2
    add x5, x3, #5
    add x5, x5, x4
    sub x5, x5, x3
    sub x10, x10, #1
    cbnz x10, .Lc04
    b _print_result
""",
        "C05": """
    mov x1, #91
    mov x2, #26
    mov x10, #3
.Lc05_outer:
    mov x9, #0
    mov x11, #1
.Lc05_train:
    cmp x11, #0
    b.eq .Lc05_good
    add x9, x9, #1
    cmp x9, #64
    b.ne .Lc05_train
    mov x11, #0
    b .Lc05_train
.Lc05_good:
target_m001_c05:
    add x3, x1, x2
    add x5, x3, #7
    sub x10, x10, #1
    cbnz x10, .Lc05_outer
    b _print_result
""",
    }

# ---------------------------------------------------------------- M002 (rob_commit_x0_exit)
def m002(c01_A, c01_B):
    # M002 Oracle = SVC exit code (reads COMMITTED X0 via ThreadContext::getReg
    # -> CPU::getArchReg -> commitRenameMap.lookup). A normal MOV x5,x0 would
    # read the FRONT (speculative) map, not the committed map, so the workload
    # ends with `svc #0` (exit syscall 93) whose x0 arg is the committed X0.
    return {
        "C01": f"""
    mov x19, #{c01_B}
    mov x8, #93
    mov x10, #5
.Lc01:
target_m002_c01:
    mov x0, #{c01_A}
    sub x10, x10, #1
    cbnz x10, .Lc01
    svc #0
""",
        "C02": """
    mov x19, #62
    mov x8, #93
    mov x10, #5
.Lc02:
target_m002_c02:
    mov x0, #12
    sub x10, x10, #1
    cbnz x10, .Lc02
    svc #0
""",
        "C03": """
    mov x19, #63
    mov x8, #93
    mov x10, #5
.Lc03:
target_m002_c03:
    mov x0, #13
    mov x0, #99
    sub x10, x10, #1
    cbnz x10, .Lc03
    svc #0
""",
        "C04": """
    mov x19, #64
    mov x8, #93
    mov x10, #5
.Lc04:
    mov x1, #1
    mov x2, #2
    mov x3, #3
    mov x4, #4
target_m002_c04:
    mov x0, #14
    sub x10, x10, #1
    cbnz x10, .Lc04
    svc #0
""",
        "C05": """
    mov x19, #65
    mov x8, #93
    mov x10, #3
.Lc05_outer:
    mov x9, #0
    mov x11, #1
.Lc05_train:
    cmp x11, #0
    b.eq .Lc05_good
    add x9, x9, #1
    cmp x9, #64
    b.ne .Lc05_train
    mov x11, #0
    b .Lc05_train
.Lc05_good:
target_m002_c05:
    mov x0, #15
    sub x10, x10, #1
    cbnz x10, .Lc05_outer
    svc #0
""",
    }

# ------------------------------------------------- M004 (rob_redirect_landing)
def m004(G, T):
    return {
        "C01": f"""
    mov x10, #3
.Lc01_outer:
    mov x9, #0
    mov x11, #1
.Lc01_train:
    cmp x11, #0
target_m004_c01:
    b.eq .Lc01_good
    add x9, x9, #1
    cmp x9, #64
    b.ne .Lc01_train
    mov x11, #0
    b .Lc01_train
.Lc01_good:
    mov x5, #{G}
    b .Lc01_merge
alt_m004_c01:
    mov x5, #{T}
    b .Lc01_merge
.Lc01_merge:
    sub x10, x10, #1
    cbnz x10, .Lc01_outer
    b _print_result
""",
        "C02": f"""
    mov x10, #3
.Lc02_outer:
    mov x9, #0
    mov x11, #0
.Lc02_train:
    cmp x11, #0
target_m004_c02:
    b.ne .Lc02_good
    add x9, x9, #1
    cmp x9, #64
    b.ne .Lc02_train
    mov x11, #1
    b .Lc02_train
.Lc02_good:
    mov x5, #{G}
    b .Lc02_merge
alt_m004_c02:
    mov x5, #{T}
    b .Lc02_merge
.Lc02_merge:
    sub x10, x10, #1
    cbnz x10, .Lc02_outer
    b _print_result
""",
        "C03": f"""
    mov x10, #3
.Lc03_outer:
    mov x9, #0
    mov x11, #1
.Lc03_train:
    cmp x11, #0
target_m004_c03:
    b.eq .Lc03_good
    add x9, x9, #1
    cmp x9, #64
    b.ne .Lc03_train
    mov x11, #0
    b .Lc03_train
.Lc03_good:
    mov x5, #{G}
    mov x5, #{G}
    b .Lc03_merge
alt_m004_c03:
    mov x5, #{T}
    b .Lc03_merge
.Lc03_merge:
    mov x5, #{G}
    sub x10, x10, #1
    cbnz x10, .Lc03_outer
    b _print_result
""",
        "C04": f"""
    mov x10, #3
.Lc04_outer:
    mov x9, #0
    mov x11, #1
.Lc04_train:
    cmp x11, #0
target_m004_c04:
    b.eq .Lc04_good
    add x9, x9, #1
    cmp x9, #64
    b.ne .Lc04_train
    mov x11, #0
    b .Lc04_train
.Lc04_good:
    mov x5, #{G}
    b .Lc04_merge
alt_m004_c04:
    mov x5, #{T}
    b .Lc04_merge
.Lc04_merge:
    add x6, x5, #0
    sub x5, x6, #0
    sub x10, x10, #1
    cbnz x10, .Lc04_outer
    b _print_result
""",
        "C05": f"""
    mov x10, #3
.Lc05_outer:
    mov x9, #0
    mov x11, #1
.Lc05_train:
    cmp x11, #0
target_m004_c05:
    b.eq .Lc05_good
    add x13, x13, #1
    add x14, x14, #1
    add x9, x9, #1
    cmp x9, #64
    b.ne .Lc05_train
    mov x11, #0
    b .Lc05_train
.Lc05_good:
    mov x5, #{G}
    cmp x10, #0
    b.eq .Lc05_merge
    mov x5, #{G}
    b .Lc05_merge
alt_m004_c05:
    mov x5, #{T}
    cmp x10, #0
    b.eq .Lc05_merge
    mov x5, #{T}
    b .Lc05_merge
.Lc05_merge:
    sub x10, x10, #1
    cbnz x10, .Lc05_outer
    b _print_result
""",
    }

# ------------------------------------------------- M005 (rob_squash_marker)
def m005(I, M):
    # Corrected structure: the child MOV X20,X21 lives in the branch's
    # fall-through (the predicted/wrong path). During warmup X21 == I so the
    # child's write X20=X21 is harmless (X20 stays I); only on the test
    # iteration is X21 set to M, so the speculatively-executed child writes
    # X20=M and, without the fault, is squashed (X20 stays I). With the fault
    # (cutoff extended to child.seq) the child survives and X20=M.
    #
    # Contexts (round-4 distinctness fix):
    #   C01 baseline  (b.eq, x11 warmup=1, test=0)
    #   C02 condition variation (b.ne, x11 warmup=0, test=1)
    #   C03 overwrite (good path re-writes X20 before the Oracle)
    #   C04 multi-consumer dependency (x5 -> x6 -> x5 chain in good path)
    #   C05 enlarged wrong-path window + subsequent control branch
    chain = "\n".join(["    add x12, x12, #1"] * 11)

    def body(ctx, cond, w11, t11, extra_wrong, good_pre, good_post):
        return f"""
    mov x20, #{I}
    mov x10, #3
.L{ctx}_outer:
    mov x21, #{I}
    mov x9, #0
    mov x11, #{w11}
.L{ctx}_train:
    add x12, x11, #1
{chain}
    cmp x12, #12
target_m005_{ctx}:
    b.{cond} .L{ctx}_good
target_m005_{ctx}_child:
    mov x20, x21
    mov x22, #999
{extra_wrong}    add x9, x9, #1
    cmp x9, #64
    b.ne .L{ctx}_train
    mov x11, #{t11}
    mov x21, #{M}
    b .L{ctx}_train
.L{ctx}_good:
{good_pre}    mov x5, x20
{good_post}    sub x10, x10, #1
    cbnz x10, .L{ctx}_outer
    b _print_result
"""

    bodies = {
        "C01": body("c01", "eq", 1, 0, "", "", ""),
        "C02": body("c02", "ne", 0, 1, "", "", ""),
        "C03": body("c03", "eq", 1, 0, "", f"    mov x20, #{I}\n", ""),
        "C04": body("c04", "eq", 1, 0, "", "",
                    "    add x6, x5, #1\n    sub x5, x6, #1\n"),
        "C05": body("c05", "eq", 1, 0,
                    "    add x13, x13, #1\n    add x14, x14, #1\n", "",
                    "    cmp x10, #0\n    b.eq .Lc05_merge2\n"
                    "    mov x5, x20\n.Lc05_merge2:\n"),
    }
    return bodies


def gen_all():
    specs = {}
    m1 = m001(9, 14)
    m2 = m002(11, 61)
    m4 = m004(101, 201)
    m5 = m005(301, 401)
    for ctx in ["C01","C02","C03","C04","C05"]:
        specs[f"m001_{ctx}"] = asm_file("m001", ctx, m1[ctx])
        specs[f"m002_{ctx}"] = asm_file("m002", ctx, m2[ctx])
        specs[f"m004_{ctx}"] = asm_file("m004", ctx, m4[ctx])
        specs[f"m005_{ctx}"] = asm_file("m005", ctx, m5[ctx])
    return specs

def main():
    os.makedirs(OUTDIR, exist_ok=True)
    specs = gen_all()
    built = []
    symmap = []
    for name, src in specs.items():
        s_path = os.path.join(OUTDIR, name + ".S")
        elf = os.path.join(OUTDIR, name)
        with open(s_path, "w") as f:
            f.write(src)
        r = subprocess.run(
            ["gcc", "-nostdlib", "-static", "-o", elf, s_path],
            capture_output=True, text=True)
        if r.returncode != 0:
            print(f"[FAIL] {name}: {r.stderr.strip()}")
            continue
        built.append(name)
        nm = subprocess.run(["nm", elf], capture_output=True, text=True).stdout
        for line in nm.splitlines():
            parts = line.split()
            if len(parts) >= 3 and parts[1] in ("T", "t") and \
               ("target_m" in parts[2] or "alt_m" in parts[2]):
                symmap.append((name, parts[2], parts[0]))
                print(f"SYM {name} {parts[2]} {parts[0]}")
    with open(os.path.join(OUTDIR, "symbols.tsv"), "w") as f:
        f.write("workload\tsymbol\taddr\n")
        for name, sym, addr in symmap:
            f.write(f"{name}\t{sym}\t{addr}\n")
    print(f"built {len(built)}/{len(specs)} workloads -> {OUTDIR}")

if __name__ == "__main__":
    main()
