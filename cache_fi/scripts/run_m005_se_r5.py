#!/usr/bin/env python3
"""Run one R5 dual-core O3 SE M005 sample."""
import argparse
import hashlib
import json
import os
import subprocess
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GEM5 = os.path.join(os.path.dirname(ROOT), "gem5", "build", "ARM", "gem5.opt")
CFG = os.path.join(ROOT, "configs", "se2_nsf.py")
MAN = os.path.join(ROOT, "workloads", "m005_se", "manifest.json")


def sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--context", required=True)
    ap.add_argument("--mode", choices=["control", "fault"], required=True)
    ap.add_argument("--timing", default="CTRL")
    ap.add_argument("--ordinal", type=int, default=0)
    ap.add_argument("--n", type=int, default=0)
    ap.add_argument("--out", required=True)
    ap.add_argument("--timeout", type=int, default=300)
    args = ap.parse_args()
    man = json.load(open(MAN))
    rec = next(r for r in man if r["ContextID"] == args.context)
    os.makedirs(args.out, exist_ok=True)
    trace = os.path.join(args.out, "trace.jsonl")
    env = dict(os.environ)
    env.update({
        "CACHEFI_MODE": args.mode,
        "CACHEFI_MODEL": "CACHE-M005",
        "CACHEFI_CONTEXT": args.context,
        "CACHEFI_TIMING": args.timing,
        "CACHEFI_SAMPLE_ID": "CACHE-M005-SE-%s-%s-R5" % (
            args.context, args.timing),
        "CACHEFI_OUT": trace,
        "CACHEFI_ORDINAL": str(args.ordinal),
        "CACHEFI_N": str(args.n),
        "CACHEFI_TRACE_ALL": "0",
        "CACHEFI_TRACE_LOADS": "0",
        "CACHEFI_TARGET_VAS": ",".join("0x%x" % a for a in rec["VAs"]),
        "CACHEFI_TARGET_PAS": ",".join(rec.get("PAs", [])),
        "CACHEFI_READER_CACHE": "system.cpu%d.dcache" % rec["reader_core"],
        "CACHEFI_BYTE_OFFSET": "0",
        "CACHEFI_BIT": "0",
        "CACHEFI_PC_LO": "0x%x" % rec["pc_lo"],
        "CACHEFI_PC_HI": "0x%x" % rec["pc_hi"],
    })
    cmd = [GEM5, "-d", os.path.join(args.out, "m5out"), CFG, rec["ELF"]]
    t0 = time.time()
    try:
        p = subprocess.run(cmd, env=env, capture_output=True, text=True,
                           timeout=args.timeout)
        rc, so, se = p.returncode, p.stdout, p.stderr
        to = False
    except subprocess.TimeoutExpired as e:
        rc = -9
        to = True
        so = (e.stdout or "")
        se = (e.stderr or "")
        if isinstance(so, bytes):
            so = so.decode(errors="replace")
        if isinstance(se, bytes):
            se = se.decode(errors="replace")
    open(os.path.join(args.out, "stdout.txt"), "w").write(so)
    open(os.path.join(args.out, "stderr.txt"), "w").write(se)
    meta = {"model": "CACHE-M005", "platform": "SE",
            "context": args.context, "timing": args.timing,
            "mode": args.mode, "ordinal": args.ordinal, "n": args.n,
            "elf": rec["ELF"], "elf_sha256": rec["sha256"],
            "returncode": rc, "timeout": to,
            "elapsed_s": round(time.time() - t0, 3), "cmd": cmd,
            "cachefi": rec, "config_sha256": sha(CFG),
            "gem5_sha256": sha(GEM5)}
    json.dump(meta, open(os.path.join(args.out, "meta.json"), "w"), indent=2)
    print(json.dumps(meta, indent=2))


if __name__ == "__main__":
    main()
