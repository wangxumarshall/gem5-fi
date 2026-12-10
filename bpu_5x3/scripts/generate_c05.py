#!/usr/bin/env python3
"""
generate_c05.py — regenerate the 5 C05 workload blocks with the reliable
"unconditional-BTB-miss" outer branch design.

Each C05 uses K=8 distinct static UNCONDITIONAL outer branches, each of which
BTB-misses exactly once (predict fall-through -> decode redirect to the shared
target block). The shared target block (single static PC) executes the frozen
model-specific target once per outer branch, then dispatches back via the x14
state register.

Layout: the shared target block + dispatch are placed BEFORE (lower address
than) the outer branches. The outer branches `b` BACKWARD to the target. The
wrong-path cascade from a BTB miss marches FORWARD through the outer-branch
nops and therefore never reaches the target block, so no wrong-path eligible
events are produced.
"""
import re
from pathlib import Path

ASM = Path("/home/sdc/gem5-fi-BPU/round4/workloads/asm")
K = 8


def dispatch(prefix, K):
    lines = [f"        cbz     x14, {prefix}_after0"]
    for i in range(1, K - 1):
        lines.append(f"        cmp     x14, #{i}")
        lines.append(f"        b.eq    {prefix}_after{i}")
    lines.append(f"        b       {prefix}_after{K - 1}")
    return "\n".join(lines)


MODELS = {
    "bpu_btb_hit": dict(
        prefix="b001_c05", done="b001_done", ret_dispatch=True, K=16,
        prologue="b001_c05:   // Control & Speculation: outer BTB-miss redirects precede target events\n"
                 "        mov     x9, #0                 // result accumulator",
        target_block=("        b       b001_c05_good          // <== target branch (BTB_HIT_MASK_ONCE)\n"
                      "        mov     x9, #0xb005            // wrong path (squashed when masked)\n"
                      "        mov     x9, #0xb005\n"
                      "        b       b001_c05_ret"),
        good_block=("b001_c05_good:\n"
                    "        mov     x9, #0xb105            // correct path\n"
                    "b001_c05_ret:\n"
                    "        ret"),
    ),
    "bpu_direction": dict(
        prefix="b002_c05", done="b002_done", ret_dispatch=True, K=24,
        prologue="b002_c05:   // Control & Speculation: 8 outer BTB-miss redirects precede 8 target events\n"
                 "        mov     x9, #0                 // result accumulator\n"
                 "        mov     x5, #7                 // target compare base (cmp x5,x5 -> taken)",
        target_block=("        cmp     x5, x5                 // EQ taken\n"
                      "        b.eq    b002_c05_good\n"
                      "        mov     x9, #0xb305            // wrong path\n"
                      "        mov     x9, #0xb305\n"
                      "        b       b002_c05_ret"),
        good_block=("b002_c05_good:\n"
                    "        mov     x9, #0xb205            // correct path\n"
                    "b002_c05_ret:\n"
                    "        ret"),
    ),
    "bpu_indirect": dict(
        prefix="b003_c05", done="b003_done", ret_dispatch=True,
        prologue="b003_c05:   // Control & Speculation: 8 outer BTB-miss redirects precede 8 target BR\n"
                 "        adr     x9, b003_c05_good         // X9 = GOOD\n"
                 "        mov     x5, #0                 // result accumulator",
        target_block=("        br      x9                     // <== target (INDIRECT_TARGET_SUBSTITUTE)\n"
                      "        mov     x5, #0xb305\n"
                      "        b       b003_c05_ret"),
        good_block=("b003_c05_good:\n"
                    "        mov     x5, #0xb305\n"
                    "        b       b003_c05_ret"),
        alt_block=("b003_c05_alt:\n"
                   "        mov     x5, #0xb205            // ALT (wrong, squashed)\n"
                   "        b       b003_c05_ret"
                   "\nb003_c05_ret:\n"
                   "        ret"),
    ),
    "bpu_ras_push": dict(
        prefix="b004_c05", done="b004_done",
        prologue="b004_c05:   // Control & Speculation: 8 outer BTB-miss redirects precede 8 target BL\n"
                 "        mov     x9, #0                 // result accumulator",
        target_block=("        bl      b004_c05_callee        // target BL (push GOOD, faulted->ALT)\n"
                      "        mov     x9, #0xb405            // return point (GOOD): correct\n"
                      "        b       b004_c05_dispatch"),
        callee_block=("b004_c05_callee:\n"
                      "        ret"),
        alt_block=("b004_c05_alt:\n"
                   "        mov     x9, #0xb505            // ALT path (wrong, squashed)\n"
                   "        b       b004_c05_dispatch"),
        good_block=None,
    ),
    "bpu_local_update": dict(
        prefix="b005_c05", done="b005_done",
        prologue="b005_c05:   // Control & Speculation: 8 outer BTB-miss redirects precede 8 U/P sequences\n"
                 "        mov     x9, #0xb505\n"
                 "        mov     x5, #0\n"
                 "        mov     x6, #1",
        target_block=("        mov     x7, #8\n"
                      "b005_c05_train:\n"
                      "        cmp     x5, x6                 // not-taken (-> 0)\n"
                      "        bl      b005_target\n"
                      "        subs    x7, x7, #1\n"
                      "        b.ne    b005_c05_train\n"
                      "        cmp     x5, x5                 // T x1 (0 -> 1)\n"
                      "        bl      b005_target\n"
                      "        cmp     x5, x5                 // U = taken (1 -> 2 crossing)\n"
                      "        bl      b005_target\n"
                      "        mov     x7, #1024\n"
                      "b005_c05_pad:\n"
                      "        add     x8, x8, #1\n"
                      "        subs    x7, x7, #1\n"
                      "        b.ne    b005_c05_pad\n"
                      "        cmp     x5, x5                 // P = taken (probe)\n"
                      "        bl      b005_target\n"
                      "        mov     x9, #0xb505            // C05 signature (b005_target clobbers x9)\n"
                      "        b       b005_c05_dispatch"),
        good_block=None,
    ),
}


def gen_model(cfg):
    prefix = cfg["prefix"]
    done = cfg["done"]
    ret_dispatch = cfg.get("ret_dispatch", False)
    K = cfg.get("K", 8)
    parts = []
    # 1. shared target block + good/alt/callee (BEFORE the entry label, so the
    #    forward-marching wrong-path cascades and the entry itself never reach it)
    parts.append(f"{prefix}_target:")
    parts.append(cfg["target_block"])
    if cfg.get("callee_block"):
        parts.append(cfg["callee_block"])
    if cfg.get("alt_block"):
        parts.append(cfg["alt_block"])
    if cfg.get("good_block"):
        parts.append(cfg["good_block"])
    parts.append("")
    if not ret_dispatch:
        # x14 compare-chain dispatch (BEFORE the entry label)
        parts.append(f"{prefix}_dispatch:")
        parts.append(dispatch(prefix, K))
        parts.append("")
    # 2. entry (prologue) — falls through directly to the outer branches (no
    #    skip branch, so no skip-branch BTB-miss can fetch the target block)
    parts.append(cfg["prologue"])
    for i in range(K):
        parts.append(f"{prefix}_outer{i}:")
        if ret_dispatch:
            parts.append(f"        bl      {prefix}_target         // outer {i} (BTB miss)")
        else:
            parts.append(f"        mov     x14, #{i}")
            parts.append(f"        b       {prefix}_target")
        parts.append(f"        nop")
        parts.append(f"{prefix}_after{i}:")
    parts.append(f"        b       {done}")
    return "\n".join(parts) + "\n"


def splice(file_name, new_block):
    path = ASM / (file_name + ".S")
    text = path.read_text()
    m = re.search(r"^b00[1-5]_c05:", text, re.MULTILINE)
    assert m, f"C05 label not found in {file_name}"
    start = m.start()
    done_m = re.search(r"^b00[1-5]_done:", text[start:], re.MULTILINE)
    assert done_m, f"done label not found after C05 in {file_name}"
    end = start + done_m.start()
    new_text = text[:start] + new_block + "\n" + text[end:]
    path.write_text(new_text)
    print(f"updated {file_name}")


for fname, cfg in MODELS.items():
    splice(fname, gen_model(cfg))

print("DONE")
