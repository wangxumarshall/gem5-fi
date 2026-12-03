#!/usr/bin/env python3
"""Regenerate only the CACHE-M005 workloads for R4 and update the manifest.

M001/M002/M003/M004/M006 sources, ELFs and manifest records are left
untouched; only the five M005 entries are rebuilt.
"""
import hashlib
import json
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gen_workloads as g

CTXS = ["C01", "C02", "C03", "C04", "C05"]
MODEL = "CACHE-M005"


def main():
    man_path = os.path.join(g.BUILD, "manifest.json")
    man = json.load(open(man_path))
    for ctx in CTXS:
        text, meta = g.m005(ctx)
        src, elf, cmd = g.build_one(MODEL, ctx)
        with open(src, "w") as f:
            f.write(text)
        subprocess.run([g.CC] + cmd, check=True)
        syms = g.symbols(elf)
        subprocess.run([g.STRIP, "-s", elf], check=True)
        rec = next(r for r in man
                   if r["ModelID"] == MODEL and r["ContextID"] == ctx)
        rec["ELF"] = elf
        rec["source"] = src
        rec["symbols"] = syms
        rec["meta"] = meta
        entry = syms["_start"] & ~0xfff
        rec["cachefi"] = {
            "target_lines": [syms["cfi_data"] + i * 64 for i in range(8)],
            "reader_core": meta["reader_core"],
            "flag_lines": [syms["cfi_flag"] + i * 64 for i in range(8)],
            # Targeted per-instruction tracing of just the payload text.
            "pc_lo": entry,
            "pc_hi": entry + 0x1000,
        }
        with open(elf, "rb") as f:
            rec["sha256"] = hashlib.sha256(f.read()).hexdigest()
        print(ctx, "elf", elf, "sha256", rec["sha256"][:16],
              "reader_core", meta["reader_core"])
    with open(man_path, "w") as f:
        json.dump(man, f, indent=2)
    print("updated", man_path)


if __name__ == "__main__":
    main()
