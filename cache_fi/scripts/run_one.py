#!/usr/bin/env python3
"""Run one CACHE-FI sample (prescan/control/fault) and preserve raw output."""
import argparse
import hashlib
import json
import os
import subprocess
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GEM5 = os.path.join(os.path.dirname(ROOT), "gem5", "build", "ARM", "gem5.opt")


def sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", required=True)
    ap.add_argument("--context", required=True)
    ap.add_argument("--timing", default="CTRL")
    ap.add_argument("--mode", choices=["prescan", "control", "fault"],
                    required=True)
    ap.add_argument("--ordinal", type=int, default=0)
    ap.add_argument("--n", type=int, default=0)
    ap.add_argument("--out", required=True)
    ap.add_argument("--timeout", type=int, default=600)
    ap.add_argument("--extra-env", default="")
    ap.add_argument("--extra-pcs", default="",
                    help="comma-separated extra PCs to trace (observation)")
    ap.add_argument("--tag", default="")
    args = ap.parse_args()

    man = json.load(open(os.path.join(ROOT, "workloads", "build",
                                      "manifest.json")))
    rec = [r for r in man if r["ModelID"] == args.model and
           r["ContextID"] == args.context]
    if not rec:
        raise SystemExit("no workload")
    rec = rec[0]
    os.makedirs(args.out, exist_ok=True)
    trace = os.path.join(args.out, "trace.jsonl")
    env = dict(os.environ)
    env.update({
        "CACHEFI_MODE": args.mode,
        "CACHEFI_MODEL": args.model,
        "CACHEFI_CONTEXT": args.context,
        "CACHEFI_TIMING": args.timing,
        "CACHEFI_SAMPLE_ID": "%s-%s-%s%s" % (args.model, args.context,
                                          args.timing,
                                          ("-"+args.tag) if args.tag else ""),
        "CACHEFI_OUT": trace,
        "CACHEFI_ORDINAL": str(args.ordinal),
        "CACHEFI_N": str(args.n),
        # Only the per-model target/consumer PCs are traced at instruction
        # granularity; all data loads are traced so L1-hit target loads keep
        # their dynamic identity.  Full-instruction tracing is too noisy.
        "CACHEFI_TRACE_ALL": "0",
        "CACHEFI_TRACE_LOADS": "1",
    })
    cf = rec["cachefi"]
    if cf.get("target_lines"):
        key = "CACHEFI_TARGET_VAS" if args.model == "CACHE-M005" else "CACHEFI_TARGET_PAS"
        env[key] = ",".join("0x%x" % a for a in cf["target_lines"])
    if cf.get("B_PAS"):
        env["CACHEFI_B_PAS"] = ",".join("0x%x" % a for a in cf["B_PAS"])
        env["CACHEFI_B_PA"] = "0x%x" % cf["B_PAS"][0]
    if cf.get("target_pc"):
        env["CACHEFI_TARGET_PC"] = "0x%x" % cf["target_pc"]
    if cf.get("byte_off") is not None:
        env["CACHEFI_BYTE_OFFSET"] = str(cf["byte_off"])
    if cf.get("bit") is not None:
        env["CACHEFI_BIT"] = str(cf["bit"])
    if cf.get("commit_pcs"):
        env["CACHEFI_COMMIT_PCS"] = ",".join(
            "0x%x" % a for a in cf["commit_pcs"])
    if cf.get("reg_pcs"):
        env["CACHEFI_REG_PCS"] = ",".join(
            "0x%x" % a for a in cf["reg_pcs"])
    if args.model == "CACHE-M005":
        env["CACHEFI_READER_CACHE"] = "system.cpu%d.dcache" % cf["reader_core"]
    for kv in args.extra_env.split(","):
        if "=" in kv:
            k, v = kv.split("=", 1)
            env[k] = v
    if args.extra_pcs:
        # Observation-only: add unlabeled dynamic PCs to the traced sets.
        extra = [p.strip() for p in args.extra_pcs.split(",") if p.strip()]
        for key in ("CACHEFI_COMMIT_PCS", "CACHEFI_REG_PCS"):
            cur = env.get(key, "")
            more = ",".join("0x%x" % int(p, 0) for p in extra)
            env[key] = (cur + "," + more) if cur else more
    cmd = [GEM5, "-d", os.path.join(args.out, "m5out"),
           os.path.join(ROOT, "configs", "se.py"), rec["ELF"]]
    t0 = time.time()
    timed_out = False
    try:
        p = subprocess.run(cmd, env=env, capture_output=True, text=True,
                           timeout=args.timeout)
        rc, sout, serr = p.returncode, p.stdout, p.stderr
    except subprocess.TimeoutExpired as e:
        timed_out = True
        rc = -9
        sout = (e.stdout or b"").decode(errors="replace") if isinstance(
            e.stdout, bytes) else (e.stdout or "")
        serr = (e.stderr or b"").decode(errors="replace") if isinstance(
            e.stderr, bytes) else (e.stderr or "")
    open(os.path.join(args.out, "stdout.txt"), "w").write(sout)
    open(os.path.join(args.out, "stderr.txt"), "w").write(serr)
    meta = {"model": args.model, "context": args.context,
            "timing": args.timing, "mode": args.mode,
            "ordinal": args.ordinal, "n": args.n,
            "elf": rec["ELF"], "elf_sha256": rec["sha256"],
            "returncode": rc, "timeout": timed_out,
            "elapsed_s": round(time.time() - t0, 3),
            "cmd": cmd, "cachefi": cf,
            "config_sha256": sha(os.path.join(ROOT, "configs", "se.py")),
            "gem5_sha256": sha(GEM5)}
    json.dump(meta, open(os.path.join(args.out, "meta.json"), "w"), indent=2)
    print(json.dumps(meta, indent=2))


if __name__ == "__main__":
    main()
