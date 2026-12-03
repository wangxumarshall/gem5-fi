#!/usr/bin/env python3
"""Restore the dual-core ARM FS checkpoint and run one M005 sample."""
import argparse
import hashlib
import json
import os
import subprocess
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GEM5 = os.path.join(os.path.dirname(ROOT), "gem5", "build", "ARM", "gem5.opt")
# R4: native O3 checkpoint created under the filter-less (nsf) Classic
# topology.  A checkpoint must be restored with the same topology.
CKPT_DIR = os.path.join(ROOT, "results_R4", "fs_boot_atomic_nsf")


def latest_ckpt():
    if not os.path.isdir(CKPT_DIR):
        return None
    cks = sorted(d for d in os.listdir(CKPT_DIR) if d.startswith("cpt."))
    return os.path.join(CKPT_DIR, cks[-1]) if cks else None


CKPT = latest_ckpt()


def sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--context", required=True)
    ap.add_argument("--mode", choices=["prescan", "control", "fault"],
                    required=True)
    ap.add_argument("--timing", default="CTRL")
    ap.add_argument("--ordinal", type=int, default=0)
    ap.add_argument("--n", type=int, default=0)
    ap.add_argument("--out", required=True)
    ap.add_argument("--checkpoint", default=None)
    ap.add_argument("--timeout", type=int, default=1200)
    ap.add_argument("--tag", default="R4")
    ap.add_argument("--nsf", action="store_true",
                    help="filter-less Classic topology (must match checkpoint)")
    args = ap.parse_args()
    if not args.checkpoint:
        args.checkpoint = latest_ckpt()
    man = json.load(open(os.path.join(ROOT, "workloads", "build",
                                      "manifest.json")))
    rec = [r for r in man if r["ModelID"] == "CACHE-M005" and
           r["ContextID"] == args.context][0]
    cf = rec["cachefi"]
    os.makedirs(args.out, exist_ok=True)
    trace = os.path.join(args.out, "trace.jsonl")
    env = dict(os.environ)
    env.update({
        "CACHEFI_MODE": args.mode,
        "CACHEFI_MODEL": "CACHE-M005",
        "CACHEFI_CONTEXT": args.context,
        "CACHEFI_TIMING": args.timing,
        "CACHEFI_SAMPLE_ID": "CACHE-M005-%s-%s-%s" % (
            args.context, args.timing, args.tag),
        "CACHEFI_OUT": trace,
        "CACHEFI_ORDINAL": str(args.ordinal),
        "CACHEFI_N": str(args.n),
        # FS restore executes the whole guest shell before the payload.
        # Tracing every guest load creates a ~1 GB trace and slows the O3
        # restore by orders of magnitude; M005 only needs snoop/POST events.
        "CACHEFI_TRACE_ALL": "0",
        "CACHEFI_TRACE_LOADS": "0",
        "CACHEFI_TARGET_VAS": ",".join("0x%x" % a
                                        for a in cf["target_lines"]),
        "CACHEFI_READER_CACHE": "system.cpu%d.dcache" % cf["reader_core"],
        "CACHEFI_BYTE_OFFSET": "0", "CACHEFI_BIT": "0",
    })
    if cf.get("pc_lo"):
        env["CACHEFI_PC_LO"] = "0x%x" % cf["pc_lo"]
        env["CACHEFI_PC_HI"] = "0x%x" % cf["pc_hi"]
    payload = os.path.join(ROOT, "fs", "payloads", args.context + ".rcS")
    cmd = [GEM5, "-d", os.path.join(args.out, "m5out"),
           os.path.join(ROOT, "configs", "fs_m005.py"),
           "--cpu", "O3", "--restore-checkpoint", args.checkpoint,
           "--readfile", payload]
    if args.nsf:
        cmd.insert(-2, "--nsf")
    t0 = time.time()
    try:
        p = subprocess.run(cmd, env=env, capture_output=True, text=True,
                           timeout=args.timeout)
        rc, so, se = p.returncode, p.stdout, p.stderr
        to = False
    except subprocess.TimeoutExpired as e:
        rc = -9; to = True
        so = (e.stdout or "").decode() if isinstance(e.stdout, bytes) else (e.stdout or "")
        se = (e.stderr or "").decode() if isinstance(e.stderr, bytes) else (e.stderr or "")
    open(os.path.join(args.out, "stdout.txt"), "w").write(so)
    open(os.path.join(args.out, "stderr.txt"), "w").write(se)
    meta = {"model": "CACHE-M005", "context": args.context,
            "timing": args.timing, "mode": args.mode,
            "ordinal": args.ordinal, "n": args.n,
            "elf": rec["ELF"], "elf_sha256": rec["sha256"],
            "returncode": rc, "timeout": to,
            "elapsed_s": round(time.time() - t0, 3), "cmd": cmd,
            "cachefi": cf, "checkpoint": args.checkpoint,
            "config_sha256": sha(os.path.join(ROOT, "configs",
                                              "fs_m005.py")),
            "gem5_sha256": sha(GEM5)}
    json.dump(meta, open(os.path.join(args.out, "meta.json"), "w"), indent=2)
    print(json.dumps(meta, indent=2))


if __name__ == "__main__":
    main()
