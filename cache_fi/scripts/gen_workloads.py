#!/usr/bin/env python3
"""Generate the 30 CACHE 5x3 AArch64 workloads and a symbol manifest."""
import hashlib
import json
import os
import subprocess

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "workloads", "src")
BUILD = os.path.join(ROOT, "workloads", "build")
LD = os.path.join(ROOT, "workloads", "link.ld")
CC = "aarch64-openEuler-linux-gcc"
NM = "llvm-nm"
OBJDUMP = "llvm-objdump"
STRIP = "llvm-strip"

MODELS = ["CACHE-M001", "CACHE-M002", "CACHE-M003",
          "CACHE-M004", "CACHE-M005", "CACHE-M006"]
CTXS = ["C01", "C02", "C03", "C04", "C05"]

PROLOGUE = """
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
"""

EPILOGUE = """
.section .bss
.balign 64
outbuf: .skip 256
"""


def m001(ctx):
    ks = [0x1234 + i * 0x11 for i in range(8)]
    k = {"C01": 0x1234, "C02": 0x2468, "C03": 0x3456,
         "C04": 0x4567, "C05": 0x5678}[ctx]
    ks[3] = k
    bit = {"C01": 0, "C02": 7, "C03": 3, "C04": 11, "C05": 15}[ctx]
    pad = 8 if ctx == "C02" else 0
    b = ["cfi_run:", "    mov x22, #0"]
    if ctx == "C05":
        b += ["    mov x20, #8", ".Lc05loop:"]
    for i in range(8):
        if ctx == "C05":
            b += ["    and x21, x20, #1", "branch_pc%d:" % i,
                  "    cbnz x21, .Ltake%d" % i,
                  "    add x22, x22, #0x1000", "    b .Ljoin%d" % i,
                  ".Ltake%d:" % i]
        b += ["    bl target%d" % i]
        if ctx == "C03":
            # The faulty MOVZ result is overwritten before any architectural
            # read; both resulting ADDs consume the overwrite version.
            b += ["overwrite_pc%d:" % i, "    movz x0, #0x7777",
                  "consume_pc%d:" % i, "    add x22, x22, x0",
                  "consume2_pc%d:" % i, "    add x22, x22, x0"]
        elif ctx == "C04":
            b += ["temp_pc%d:" % i, "    add x2, x0, #3",
                  "    movz x3, #0x5a",
                  "eor_pc%d:" % i, "    eor x2, x2, x3",
                  "consume_pc%d:" % i, "    add x22, x22, x2"]
        else:
            b += ["consume_pc%d:" % i, "    add x22, x22, x0"]
        if ctx == "C05":
            b += [".Ljoin%d:" % i]
    if ctx == "C05":
        b += ["    subs x20, x20, #1", "    b.ne .Lc05loop"]
    b += ["    mov x0, x22", "    bl cfi_print",
          "    mov x0, #0", "    mov x8, #93", "    svc #0"]
    t = ['.section .text.target,"ax"']
    for i in range(8):
        t += [".balign 64", "target%d:" % i]
        if pad:
            t += [".fill %d, 4, 0xd503201f" % (pad // 4)]
        t += ["target_pc%d:" % i, "    movz x0, #0x%x" % ks[i], "    ret"]
    bit = 5 + bit
    meta = {"target_names": ["target%d" % i for i in range(8)],
            "pc_names": ["target_pc%d" % i for i in range(8)],
            "branch_names": ["branch_pc%d" % i for i in range(8)],
            "consumer_names": [n % i for i in range(8)
                               for n in (["consume_pc%d", "consume2_pc%d"]
                                         if ctx == "C03" else
                                         ["consume_pc%d", "temp_pc%d",
                                          "eor_pc%d"] if ctx == "C04" else
                                         ["consume_pc%d"])],
            "overwrite_names": ["overwrite_pc%d" % i for i in range(8)]
                               if ctx == "C03" else [],
            "bit": bit, "byte_off": pad + bit // 8,
            "k": ks}
    return "\n".join([PROLOGUE] + b + t + [EPILOGUE]), meta


def m002(ctx):
    b = ["cfi_run:", "    ldr x9, =A", "    ldr x10, =B",
         "    ldr x20, =64", "    mov x22, #0", "    ldr x11, [x9]",
         "    ldr x12, [x10]", ".Lloop:"]
    if ctx == "C02":
        b += ["preload_pc:", "    ldr x12, [x10]",
              "target_ldr:", "    ldr x0, [x9]"]
    else:
        b += ["target_ldr:", "    ldr x0, [x9]"]
    if ctx == "C03":
        # The wrong-way value enters an AND/ADD temporary chain, then a
        # correct A reload overwrites the architecturally visible x0.
        b += ["temp_pc:", "    and x24, x0, #0x3f",
              "temp2_pc:", "    add x24, x24, #1",
              "reload_pc:", "    ldr x0, [x9]"]
    elif ctx == "C04":
        b += ["temp_pc:", "    add x2, x0, x0, lsl #1",
              "    movz x3, #0x33",
              "temp2_pc:", "    eor x0, x2, x3"]
    elif ctx == "C05":
        b += ["cmp_pc:", "    cmp x0, x11", "branch_pc:", "    b.ne .Ltake",
              "    mov x0, #0", "    b .Lmerge", ".Ltake:",
              "take_pc:", "    eor x0, x0, x10", ".Lmerge:"]
    b += ["consumer_pc:", "    add x22, x22, x0", "    subs x20, x20, #1",
          "    b.ne .Lloop", "    mov x0, x22", "    bl cfi_print", "    mov x0, #0", "    mov x8, #93", "    svc #0"]
    data = [".section .data", ".balign 4096", "A:",
            "    .quad 0xAAAAAAAAAAAAAAAA",
            "    .balign 4096", "B:", "    .quad 0xBBBBBBBBBBBBBBBB"]
    extra = {"C01": [],
             "C02": ["preload_pc"],
             "C03": ["temp_pc", "temp2_pc", "reload_pc"],
             "C04": ["temp_pc", "temp2_pc"],
             "C05": ["cmp_pc", "take_pc", "branch_pc"]}[ctx]
    meta = {"A": "A", "B": "B", "offset": 0, "bit": 0,
            "target_pc": "target_ldr",
            "trace_names": ["target_ldr", "consumer_pc"] + extra}
    return "\n".join([PROLOGUE] + b + data + [EPILOGUE]), meta


def _bss_lines(names, stride=4096):
    out = [".section .bss", ".balign 4096"]
    first = True
    for i, n in enumerate(names):
        if not first:
            out.append("    .skip %d" % (stride - 64))
        out.append("%s:" % n)
        out.append("    .skip 64")
        first = False
    return out


def _addr(base, off, tmp="x11"):
    out = []
    hi = off & ~0xfff
    lo = off & 0xfff
    if hi:
        out.append("    add %s, %s, #%d, lsl #12" % (tmp, base, hi >> 12))
        base = tmp
    if lo or not hi:
        out.append("    add %s, %s, #%d" % (tmp, base, lo))
        base = tmp
    return out, base


def _ld(rt, base, off, tmp="x11"):
    if off < 32000:
        return ["    ldr %s, [%s, #%d]" % (rt, base, off)]
    out, base = _addr(base, off, tmp)
    return out + ["    ldr %s, [%s]" % (rt, base)]


def _st(rt, base, off, tmp="x11"):
    if off < 32000:
        return ["    str %s, [%s, #%d]" % (rt, base, off)]
    out, base = _addr(base, off, tmp)
    return out + ["    str %s, [%s]" % (rt, base)]


def _ld_labeled(rt, base, off, label, tmp="x11"):
    """_ld with the label attached to the actual LDR (not to address math)."""
    if off < 32000:
        return ["%s:" % label, "    ldr %s, [%s, #%d]" % (rt, base, off)]
    out, base = _addr(base, off, tmp)
    return out + ["%s:" % label, "    ldr %s, [%s]" % (rt, base)]


def _st_labeled(rt, base, off, label, tmp="x11"):
    """_st with the label attached to the actual STR (not to address math)."""
    if off < 32000:
        return ["%s:" % label, "    str %s, [%s, #%d]" % (rt, base, off)]
    out, base = _addr(base, off, tmp)
    return out + ["%s:" % label, "    str %s, [%s]" % (rt, base)]


def m003(ctx):
    names = ["D0", "D1", "D2", "D3"] + ["F%d" % i for i in range(8)]
    b = ["cfi_run:", "    mov x22, #0"]
    for i in range(4):
        b += ["    ldr x9, =D%d" % i, "init_ldr%d:" % i,
              "    ldr x10, [x9]"]
    if ctx == "C05":
        b += ["    ldr x9, =CTRL", "    ldr x21, [x9]", "branch_pc:",
              "    cbnz x21, .Lre", "    add x22, x22, #1", "    b .Ldone",
              ".Lre:"]
    else:
        b += [".Lre:"]
    if ctx == "C03":
        # Evict every L2 set (256 sets) with 20 distinct lines each so the
        # corrupt D block is displaced without ever being read by the CPU.
        b += ["    ldr x9, =EV"]
        # 20 *distinct* lines per L2 set: line (r*256+j) hits set j.
        for r in range(20):
            for j in range(256):
                b += _ld("x10", "x9", (r * 256 + j) * 64)
        b += ["    dmb ish"]
        for i in range(4):
            b += ["    ldr x9, =D%d" % i,
                  "c03_reload_pc%d:" % i, "    ldr x0, [x9, #8]",
                  "c03_cons_pc%d:" % i, "    add x22, x22, x0"]
    else:
        for i in range(4):
            for j in range(8):
                b += ["    ldr x9, =F%d" % j, "    ldr x10, [x9]"]
            # Force all eight same-set filler fills to complete before the
            # demand reload, so the target line is really gone from L1D.
            b += ["    dmb ish"]
            b += ["    ldr x9, =D%d" % i]
            if ctx == "C01":
                b += ["reload_pc%d:" % i, "tgt_ldr%d:" % i,
                      "    ldr x0, [x9]"]
            else:
                b += ["reload_pc%d:" % i, "    ldr x0, [x9]"]
                if ctx == "C02":
                    b += ["tgt_ldr%d:" % i, "    ldr x1, [x9, #32]",
                          "cons_pc%d:" % i, "    add x0, x0, x1"]
                elif ctx == "C04":
                    b += ["tgt_ldr%d:" % i, "    ldr x1, [x9, #8]",
                          "tgt_ldr2_%d:" % i, "    ldr x2, [x9, #16]",
                          "cons_pc%d:" % i, "    add x0, x0, x1",
                          "cons2_pc%d:" % i, "    add x0, x0, x2"]
                elif ctx == "C05":
                    b += ["tgt_ldr%d:" % i, "    ldr x1, [x9, #16]",
                          "cons_pc%d:" % i, "    add x0, x0, x1"]
            b += ["acc_pc%d:" % i, "    add x22, x22, x0"]
    if ctx == "C05":
        b += [".Ldone:"]
    b += ["    mov x0, x22", "    bl cfi_print", "    mov x0, #0", "    mov x8, #93", "    svc #0"]
    data = _bss_lines(names)
    if ctx == "C03":
        data += ["    .balign 4096", "EV:",
                 "    .skip %d" % (20 * 256 * 64)]
    if ctx == "C05":
        data += [".section .data", ".balign 64", "CTRL:", "    .quad 1"]
    off = {"C01": 0, "C02": 32, "C03": 8, "C04": 8, "C05": 16}[ctx]
    bit = {"C01": 0, "C02": 1, "C03": 2, "C04": 3, "C05": 4}[ctx]
    meta = {"targets": ["D0", "D1", "D2", "D3"], "byte_off": off,
            "bit": bit, "phase": "first_fill"}
    return "\n".join([PROLOGUE] + b + data + [EPILOGUE]), meta


def m004(ctx):
    b = ["cfi_run:", "    mov x22, #0",
         "    ldr x9, =D0", "    ldr x10, =COLD"]
    if ctx == "C05":
        b += ["    ldr x21, =CTRL", "    ldr x21, [x21]", "branch_pc:",
              "    cbnz x21, .Lst", "    add x22, x22, #1", "    b .Ldone",
              ".Lst:"]
    for j in range(17):
        b += ["    ldr x1, =0x%x" % (0x1000 + j)]
        b += _st_labeled("x1", "x9", j * 0x4000, "store_pc%d" % j)
        if ctx == "C02":
            b += ["    ldr x2, =0x%x" % (0x2000 + j)]
            b += _st_labeled("x2", "x9", j * 0x4000 + 8, "store2_pc%d" % j)
    for j in range(17):
        b += _ld("x1", "x10", j * 0x4000)
    for j in range(17):
        b += _ld_labeled("x0", "x9", j * 0x4000, "cold_ldr%d" % j)
        if ctx == "C02":
            b += _ld_labeled("x2", "x9", j * 0x4000 + 8,
                             "cold_extra_pc%d" % j)
            b += ["cold_mix_pc%d:" % j, "    add x0, x0, x2"]
        elif ctx == "C04":
            b += _ld_labeled("x2", "x9", j * 0x4000 + 8,
                             "cold_extra_pc%d" % j)
            b += ["cold_mix_pc%d:" % j, "    add x0, x0, x2"]
        elif ctx == "C05":
            b += _ld_labeled("x2", "x9", j * 0x4000 + 16,
                             "cold_extra_pc%d" % j)
            b += ["cold_mix_pc%d:" % j, "    add x0, x0, x2"]
        b += ["cold_cons_pc%d:" % j, "    add x22, x22, x0"]
    if ctx == "C03":
        for j in range(17):
            b += ["    ldr x1, =0x%x" % (0x3000 + j)]
            b += _st_labeled("x1", "x9", j * 0x4000,
                             "fix_store_pc%d" % j)
        for j in range(17):
            b += _ld_labeled("x0", "x9", j * 0x4000, "fix_ldr_pc%d" % j)
            b += ["fix_cons_pc%d:" % j, "    add x22, x22, x0"]
    if ctx == "C05":
        b += [".Ldone:"]
    b += ["    mov x0, x22", "    bl cfi_print", "    mov x0, #0", "    mov x8, #93", "    svc #0"]
    data = _bss_lines(["D0"], 0x4000)
    data += ["    .skip %d" % (17 * 0x4000 - 64), "COLD:", "    .skip %d" %
             (17 * 0x4000)]
    if ctx == "C05":
        data += [".section .data", ".balign 64", "CTRL:", "    .quad 1"]
    meta = {"targets": ["D0"], "stride": 0x4000, "count": 17,
            "byte_off": {"C01": 0, "C02": 8, "C03": 0, "C04": 8,
                         "C05": 16}[ctx],
            "bit": {"C01": 0, "C02": 1, "C03": 2, "C04": 3, "C05": 4}[ctx]}
    return "\n".join([PROLOGUE] + b + data + [EPILOGUE]), meta


def m006(ctx):
    b = ["cfi_run:", "    mov x22, #0", "    ldr x9, =D0"]
    for g in range(4):
        order = [i for i in range(16) if not (ctx == "C02" and i == 1)]
        if ctx == "C02":
            # B is way 1; move its touch to the MRU position just before C.
            order.append(1)
        for i in order:
            b += _ld("x10", "x9", g * 64 + i * 0x4000)
        if ctx == "C05":
            b += ["    ldr x21, =CTRL", "    ldr x21, [x21]",
                  "branch_pc%d:" % g, "    cbnz x21, .Lc%d" % g,
                  "    b .Lskip%d" % g, ".Lc%d:" % g]
            b += _ld_labeled("x10", "x9", g * 64 + 16 * 0x4000,
                             "C_first_pc%d" % g)
            b += [".Lskip%d:" % g]
        else:
            b += _ld_labeled("x10", "x9", g * 64 + 16 * 0x4000,
                             "C_first_pc%d" % g)
    for g in range(4):
        for i in range(2, 10):
            b += _ld("x10", "x9", g * 64 + i * 0x4000)
        b += _ld_labeled("x10", "x9", g * 64 + 16 * 0x4000,
                         "C_second_pc%d" % g)
        b += ["    dmb ish"]
        if ctx == "C03":
            b += _ld("x11", "x9", g * 64 + 0x4000)
        b += _ld_labeled("x0", "x9", g * 64 + 0x4000,
                         "B_probe_pc%d" % g)
        if ctx == "C04":
            b += _ld("x2", "x9", g * 64 + 0x4000 + 8)
            b += ["    add x0, x0, x2"]
        b += ["cons_pc%d:" % g, "    add x22, x22, x0"]
    b += ["    mov x0, x22", "    bl cfi_print", "    mov x0, #0", "    mov x8, #93", "    svc #0"]
    data = [".section .bss", ".balign 4096", "D0:",
            "    .skip %d" % (4 * 17 * 0x4000)]
    if ctx == "C05":
        data += [".section .data", ".balign 64", "CTRL:", "    .quad 1"]
    meta = {"base": "D0", "groups": 4, "ways": 16,
            "B_offsets": [g * 64 + 0x4000 for g in range(4)],
            "C_offsets": [g * 64 + 16 * 0x4000 for g in range(4)],
            "branch_names": ["branch_pc%d" % g for g in range(4)],
            "byte_off": 0, "bit": 0}
    return "\n".join([PROLOGUE] + b + data + [EPILOGUE]), meta


M005_C = r'''
#define _GNU_SOURCE
#include <pthread.h>
#include <sched.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>

static volatile uint64_t cfi_data[8][8] __attribute__((aligned(64)));
static volatile uint64_t cfi_flag[8][8] __attribute__((aligned(64)));
static volatile uint64_t cfi_ready[8][8] __attribute__((aligned(64)));
static volatile uint64_t cfi_result[8];

static void pin(int cpu)
{
    cpu_set_t set;
    CPU_ZERO(&set);
    CPU_SET(cpu, &set);
    sched_setaffinity(0, sizeof(set), &set);
}

static void *reader(void *arg)
{
    (void)arg;
    pin(__READER_CORE__);
    for (int i = 0; i < 8; i++) {
        (void)cfi_data[i][0];             /* preload clean shared old value O */
        __atomic_store_n(&cfi_ready[i][0], 1, __ATOMIC_RELEASE);
        while (__atomic_load_n(&cfi_flag[i][0], __ATOMIC_ACQUIRE) !=
               (uint64_t)(0x5000 + i))
            ;
        uint64_t post = cfi_data[i][0];
        __CONTEXT_READER__
        cfi_result[i] = post;
    }
    return NULL;
}

static void *writer(void *arg)
{
    (void)arg;
    pin(__WRITER_CORE__);
    for (int i = 0; i < 8; i++) {
        while (__atomic_load_n(&cfi_ready[i][0], __ATOMIC_ACQUIRE) == 0)
            ;
        __atomic_store_n(&cfi_data[i][0], (uint64_t)(0x1000 + i),
                         __ATOMIC_RELAXED);
        __atomic_store_n(&cfi_flag[i][0], (uint64_t)(0x5000 + i),
                         __ATOMIC_RELEASE);
    }
    return NULL;
}

int main(void)
{
    pthread_t rt, wt;
    pthread_create(&rt, NULL, reader, NULL);
    pthread_create(&wt, NULL, writer, NULL);
    pthread_join(rt, NULL);
    pthread_join(wt, NULL);
    uint64_t sum = 0;
    for (int i = 0; i < 8; i++) {
        printf("M005 i=%d post=%016llx\n", i,
               (unsigned long long)cfi_result[i]);
        __CONTEXT_SUM__
    }
    printf("M005_SUM=%016llx\n", (unsigned long long)sum);
    return 0;
}
'''

# (reader_extra, sum_expr, pre_post)
# C03 must not zero the result: its masking path is real L1D eviction and
# correct re-fill of the stale line before the acquire/POST read.
M005_CTX = {
    "C01": ("", "sum += cfi_result[i];", ""),
    "C02": ("", "sum += cfi_result[i] ^ 0x55;", ""),
    "C03": ("", "sum += cfi_result[i];",
            "evict_l1d(cfi_conf, &cfi_data[i][0]);"),
    "C04": ("", "sum += cfi_result[i] * 3 + (cfi_result[i] >> 3);", ""),
    "C05": ("",
            "sum += c05_cond(cfi_result[i], (u64)(0x1000 + i));", ""),
}


def m005(ctx):
    rc = {"C01": 0, "C02": 1, "C03": 0, "C04": 0, "C05": 0}[ctx]
    wc = {"C01": 1, "C02": 0, "C03": 1, "C04": 1, "C05": 1}[ctx]
    rfun, rsum, rpre = M005_CTX[ctx]
    tpl = open(os.path.join(SRC, "CACHE-M005-fs-template.c")).read()
    src = tpl.replace("__READER_CORE__", str(rc))
    src = src.replace("__WRITER_CORE__", str(wc))
    src = src.replace("__CONTEXT_PRE_POST__", rpre)
    src = src.replace("__CONTEXT_READER__", rfun)
    src = src.replace("__CONTEXT_SUM__", rsum)
    meta = {"reader_core": rc, "writer_core": wc,
            "data_offsets": [i * 64 for i in range(8)],
            "flag_offsets": [i * 64 for i in range(8)],
            "context": ctx}
    return src, meta


def symbols(elf):
    p = subprocess.run([NM, elf], capture_output=True, text=True, check=True)
    out = {}
    for line in p.stdout.splitlines():
        f = line.split()
        if len(f) >= 3 and f[-1] not in out:
            try:
                out[f[-1]] = int(f[0], 16)
            except ValueError:
                pass
    return out


def build_one(model, ctx):
    if model == "CACHE-M005":
        src = os.path.join(SRC, "%s-%s.c" % (model, ctx))
        elf = os.path.join(BUILD, "%s-%s" % (model, ctx))
        ld = os.path.join(ROOT, "workloads", "link_m005.ld")
        return src, elf, ["-nostdlib", "-static", "-ffreestanding",
                          "-fno-stack-protector", "-fno-builtin",
                          "-fno-asynchronous-unwind-tables",
                          "-fno-unwind-tables", "-O2", "-Wl,-N",
                          "-T", ld, "-o", elf, src]
    src = os.path.join(SRC, "%s-%s.S" % (model, ctx))
    elf = os.path.join(BUILD, "%s-%s" % (model, ctx))
    return src, elf, ["-nostdlib", "-static", "-T", LD, "-o", elf, src]


def _load_segments(elf):
    import struct
    data = open(elf, "rb").read()
    if data[:4] != b"\x7fELF" or data[4] != 2:
        return []
    e_phoff = struct.unpack_from("<Q", data, 0x20)[0]
    e_phentsize = struct.unpack_from("<H", data, 0x36)[0]
    e_phnum = struct.unpack_from("<H", data, 0x38)[0]
    segs = []
    cur = 0
    for i in range(e_phnum):
        off = e_phoff + i * e_phentsize
        p_type = struct.unpack_from("<I", data, off)[0]
        if p_type != 1:
            continue
        p_vaddr = struct.unpack_from("<Q", data, off + 16)[0]
        p_memsz = struct.unpack_from("<Q", data, off + 40)[0]
        if not p_memsz:
            continue
        cur = (cur + 0xfff) & ~0xfff
        segs.append((p_vaddr, p_vaddr + p_memsz, cur))
        cur += (p_memsz + 0xfff) & ~0xfff
    return segs


def phys_addr(va, elf=None):
    if elf is None:
        return va
    for lo, hi, base in _load_segments(elf):
        if lo <= va < hi:
            return base + (va - lo)
    return va


def main():
    os.makedirs(SRC, exist_ok=True)
    os.makedirs(BUILD, exist_ok=True)
    man = []
    for m in MODELS:
        for c in CTXS:
            if m == "CACHE-M005":
                text, meta = m005(c)
            else:
                text, meta = globals()[m.split("-")[1].lower()](c)
            src, elf, cmd = build_one(m, c)
            with open(src, "w") as f:
                f.write(text)
            full = ([CC] + cmd) if m == "CACHE-M005" else ([CC] + cmd)
            subprocess.run(full, check=True)
            syms = symbols(elf)
            if m == "CACHE-M005":
                # Keep the symbols for the manifest first, then strip the
                # transferred image; the FS payload is base64 in a shell
                # script and every byte costs guest execution time.
                subprocess.run([STRIP, "-s", elf], check=True)
            rec = {"ModelID": m, "ContextID": c, "ELF": elf,
                   "source": src, "symbols": syms, "meta": meta}
            if m == "CACHE-M001":
                names1 = []
                for n in (meta["pc_names"] + meta["branch_names"] +
                          meta["consumer_names"] + meta["overwrite_names"]):
                    if n in syms and syms[n] not in names1:
                        names1.append(syms[n])
                rec["cachefi"] = {
                    "target_lines": [phys_addr(syms[n] & ~63, elf)
                                     for n in meta["target_names"]],
                    "target_pc": syms[meta["pc_names"][3]],
                    "byte_off": meta["byte_off"], "bit": meta["bit"],
                    "commit_pcs": names1,
                    "reg_pcs": names1}
            elif m == "CACHE-M002":
                names2 = []
                for n in meta["trace_names"]:
                    if n in syms and syms[n] not in names2:
                        names2.append(syms[n])
                rec["cachefi"] = {
                    "target_lines": [phys_addr(syms["A"] & ~63, elf)],
                    "B_PAS": [phys_addr(syms["B"] & ~63, elf)],
                    "byte_off": 0, "bit": 0,
                    "commit_pcs": names2,
                    "reg_pcs": names2}
            elif m == "CACHE-M003":
                names3 = []
                for i in range(4):
                    for pre in ("init_ldr", "reload_pc", "tgt_ldr",
                                "tgt_ldr2_", "cons_pc", "cons2_pc", "acc_pc",
                                "c03_reload_pc", "c03_cons_pc"):
                        n = "%s%d" % (pre, i)
                        if n in syms and syms[n] not in names3:
                            names3.append(syms[n])
                rec["cachefi"] = {
                    "target_lines": [phys_addr(syms["D%d" % i] & ~63, elf)
                                     for i in range(4)],
                    "byte_off": meta["byte_off"], "bit": meta["bit"],
                    "commit_pcs": names3 +
                                  ([syms["branch_pc"]] if "branch_pc" in syms else []),
                    "reg_pcs": names3}
            elif m == "CACHE-M004":
                names4 = []
                for i in range(17):
                    for pre in ("store_pc", "store2_pc", "cold_ldr",
                                "cold_extra_pc", "cold_mix_pc",
                                "cold_cons_pc", "fix_store_pc",
                                "fix_ldr_pc", "fix_cons_pc"):
                        n = "%s%d" % (pre, i)
                        if n in syms and syms[n] not in names4:
                            names4.append(syms[n])
                if "branch_pc" in syms and syms["branch_pc"] not in names4:
                    names4.append(syms["branch_pc"])
                rec["cachefi"] = {
                    "target_lines": [phys_addr(syms["D0"] + j * 0x4000, elf)
                                     for j in range(17)],
                    "byte_off": meta["byte_off"], "bit": meta["bit"],
                    "commit_pcs": names4,
                    "reg_pcs": names4}
            elif m == "CACHE-M005":
                rec["cachefi"] = {
                    "target_lines": [syms["cfi_data"] + i * 64 for i in range(8)],
                    "reader_core": meta["reader_core"],
                    "flag_lines": [syms["cfi_flag"] + i * 64 for i in range(8)]}
            elif m == "CACHE-M006":
                names6 = [syms[n] for n in meta.get("branch_names", [])
                          if n in syms]
                for i in range(4):
                    for pre in ("C_first_pc", "C_second_pc",
                                "B_probe_pc", "cons_pc"):
                        n = "%s%d" % (pre, i)
                        if n in syms and syms[n] not in names6:
                            names6.append(syms[n])
                rec["cachefi"] = {
                    "target_lines": [phys_addr(syms["D0"] + g * 64 + 16 * 0x4000, elf)
                                     for g in range(4)],
                    "B_PAS": [phys_addr(syms["D0"] + g * 64 + 0x4000, elf)
                              for g in range(4)],
                    "byte_off": meta["byte_off"], "bit": meta["bit"],
                    "commit_pcs": names6,
                    "reg_pcs": names6}
            with open(elf, "rb") as f:
                rec["sha256"] = hashlib.sha256(f.read()).hexdigest()
            man.append(rec)
    with open(os.path.join(BUILD, "manifest.json"), "w") as f:
        json.dump(man, f, indent=2)
    print("built", len(man), "workloads")


if __name__ == "__main__":
    main()
