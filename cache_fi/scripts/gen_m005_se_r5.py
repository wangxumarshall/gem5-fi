#!/usr/bin/env python3
"""Generate the five dual-core O3 SE M005 workloads (R5)."""
import hashlib
import json
import os
import subprocess

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TPL = os.path.join(ROOT, "scripts", "CACHE-M005-SE-template.c")
OUTDIR = os.path.join(ROOT, "workloads", "m005_se")
SRCDIR = os.path.join(OUTDIR, "src")
BUILDDIR = os.path.join(OUTDIR, "build")
CC = "aarch64-openEuler-linux-gcc"
NM = "llvm-nm"

C05_HELPER = """static __attribute__((noinline)) uint64_t c05_branch(uint64_t post,
                                                     uint64_t expect)
{
    if (post == expect)
        return post;
    return post ^ 0x8000;
}"""

CTX = {
    "C01": dict(rc=0, wc=1, prepost="", writer_post="", extra="",
                nval="(0x1000 + i)", epoch="(0x5000 + i)",
                sum="sum += cfi_result[i];", helper=""),
    "C02": dict(rc=0, wc=1, prepost="", writer_post="", extra="",
                nval="(0x2000 + i)", epoch="(0x6000 + i)",
                sum="sum += cfi_result[i];", helper=""),
    "C03": dict(rc=0, wc=1, prepost=("evict(cfi_conf, &cfi_data[i][0]); "
                     "__atomic_thread_fence(__ATOMIC_SEQ_CST);"),
                writer_post="evict(cfi_conf, &cfi_data[i][0]);", extra="", nval="(0x1000 + i)", epoch="(0x5000 + i)",
                sum="sum += cfi_result[i];", helper=""),
    "C04": dict(rc=0, wc=1, prepost="", writer_post="",
                extra="cfi_aux[i] = post * 5 + 1;",
                nval="(0x1000 + i)", epoch="(0x5000 + i)",
                sum=("sum += cfi_result[i] * 3 + (cfi_result[i] >> 3) + "
                     "cfi_aux[i];"), helper=""),
    "C05": dict(rc=0, wc=1, prepost="", writer_post="",
                extra="cfi_aux[i] = c05_branch(post, (uint64_t)(%s));",
                nval="(0x1000 + i)", epoch="(0x5000 + i)",
                sum="sum += cfi_aux[i];", helper=C05_HELPER),
}


def symbols(elf):
    p = subprocess.run([NM, elf], capture_output=True, text=True, check=True)
    out = {}
    for line in p.stdout.splitlines():
        f = line.split()
        if len(f) >= 3:
            try:
                out.setdefault(f[-1], int(f[0], 16))
            except ValueError:
                pass
    return out


def main():
    os.makedirs(SRCDIR, exist_ok=True)
    os.makedirs(BUILDDIR, exist_ok=True)
    tpl = open(TPL).read()
    man = []
    for ctx, c in CTX.items():
        extra = c["extra"]
        if ctx == "C05":
            extra = extra % c["nval"]
        src = tpl.replace("@RC@", str(c["rc"])).replace("@WC@", str(c["wc"]))
        src = src.replace("@NVAL@", c["nval"]).replace("@EPOCH@", c["epoch"])
        src = src.replace("@PREPOST@", c["prepost"])
        src = src.replace("@WRITER_POST@", c["writer_post"])
        src = src.replace("@READER_EXTRA@", extra).replace("@SUM@", c["sum"])
        src = src.replace("@C05_HELPER@", c["helper"])
        sp = os.path.join(SRCDIR, "CACHE-M005-SE-" + ctx + ".c")
        ep = os.path.join(BUILDDIR, "CACHE-M005-SE-" + ctx)
        open(sp, "w").write(src)
        subprocess.run([CC, "-O2", "-static", "-pthread", "-fno-pie",
                        "-no-pie", "-fno-if-conversion", "-fno-if-conversion2",
                        "-fno-tree-vectorize", "-o", ep, sp], check=True)
        syms = symbols(ep)
        vas = [syms["cfi_data"] + i * 64 for i in range(8)]
        starts = [syms[n] for n in ("main", "writer", "c05_branch")
                  if n in syms]
        pc_hi = max(s + 0x200 for s in starts)
        pc_lo = min(starts)
        rec = dict(ContextID=ctx, ELF=ep, source=sp, reader_core=c["rc"],
                   writer_core=c["wc"], VAs=vas, pc_lo=pc_lo,
                   pc_hi=pc_hi,
                   sha256=hashlib.sha256(open(ep, "rb").read()).hexdigest())
        man.append(rec)
        print(ctx, "reader", c["rc"], "pc", hex(rec["pc_lo"]),
              hex(pc_hi), "sha", rec["sha256"][:16])
    json.dump(man, open(os.path.join(OUTDIR, "manifest.json"), "w"), indent=2)
    print("wrote", os.path.join(OUTDIR, "manifest.json"))


if __name__ == "__main__":
    main()
