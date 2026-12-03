#!/usr/bin/env python3
"""Generate CACHE-M004-C03-SW (weak consumption / software isolation)."""
import hashlib
import json
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gen_workloads as g

MODEL, CTX = "CACHE-M004", "C03-SW"
SRC = os.path.join(g.SRC, MODEL + "-" + CTX + ".S")
ELF = os.path.join(g.BUILD, MODEL + "-" + CTX)
N = 17
STRIDE = 0x4000


def build_asm():
    b = ["cfi_run:", "    mov x22, #0", "    ldr x9, =D0",
         "    ldr x10, =COLD"]
    for j in range(N):
        b += ["    ldr x1, =0x%x" % (0x1000 + j)]
        b += g._st_labeled("x1", "x9", j * STRIDE, "sw_store_pc%d" % j)
    for j in range(N):
        b += g._ld_labeled("x1", "x10", j * STRIDE, "sw_cold_pc%d" % j)
    for j in range(N):
        b += g._ld_labeled("x0", "x9", j * STRIDE, "sw_load_pc%d" % j)
        b += ["sw_consume_pc%d:" % j, "    add x3, x0, x0"]
        b += ["sw_overwrite_pc%d:" % j, "    movz x3, #0x%x" % (0x1000 + j)]
        b += ["sw_final_pc%d:" % j, "    add x22, x22, x3"]
    b += ["    mov x0, x22", "    bl cfi_print",
          "    mov x0, #0", "    mov x8, #93", "    svc #0"]
    data = [".section .bss", ".balign 4096", "D0:",
            "    .skip %d" % (N * STRIDE), "COLD:",
            "    .skip %d" % (N * STRIDE)]
    return chr(10).join([g.PROLOGUE] + b + data + [g.EPILOGUE])


def main():
    open(SRC, "w").write(build_asm())
    subprocess.run([g.CC, "-nostdlib", "-static", "-T", g.LD, "-o", ELF, SRC],
                   check=True)
    syms = g.symbols(ELF)
    labels = []
    for j in range(N):
        for pre in ("sw_store_pc", "sw_cold_pc", "sw_load_pc",
                    "sw_consume_pc", "sw_overwrite_pc", "sw_final_pc"):
            nm = pre + str(j)
            if nm in syms and syms[nm] not in labels:
                labels.append(syms[nm])
    rec = {
        "ModelID": MODEL, "ContextID": CTX, "ELF": ELF, "source": SRC,
        "symbols": syms,
        "meta": {"targets": ["D0"], "stride": STRIDE, "count": N,
                 "byte_off": 0, "bit": 2, "kind": "weak_consumption"},
        "cachefi": {
            "target_lines": [g.phys_addr(syms["D0"] + j * STRIDE, ELF)
                             for j in range(N)],
            "byte_off": 0, "bit": 2,
            "commit_pcs": labels, "reg_pcs": labels},
    }
    with open(ELF, "rb") as f:
        rec["sha256"] = hashlib.sha256(f.read()).hexdigest()
    man_path = os.path.join(g.BUILD, "manifest.json")
    man = json.load(open(man_path))
    man = [r for r in man
           if not (r.get("ModelID") == MODEL and r.get("ContextID") == CTX)]
    man.append(rec)
    json.dump(man, open(man_path, "w"), indent=2)
    print("built", ELF, "sha256", rec["sha256"][:16],
          "targets", len(rec["cachefi"]["target_lines"]),
          "pcs", len(labels))


if __name__ == "__main__":
    main()
