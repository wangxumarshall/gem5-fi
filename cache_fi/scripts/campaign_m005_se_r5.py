#!/usr/bin/env python3
"""Run the R5 dual-core O3 SE M005 controls and 5x3 fault candidates."""
import argparse
import concurrent.futures as cf
import csv
import json
import math
import os
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RES = os.path.join(ROOT, "results_repro_m005_se")
RUN = os.path.join(ROOT, "scripts", "run_m005_se_r5.py")
CTX = ["C01", "C02", "C03", "C04", "C05"]
TIM = ["T01", "T02", "T03"]


def run_one(ctx, mode, timing, ordinal, n, out):
    os.makedirs(out, exist_ok=True)
    cmd = [sys.executable, RUN, "--context", ctx, "--mode", mode,
           "--timing", timing, "--ordinal", str(ordinal), "--n", str(n),
           "--out", out]
    p = subprocess.run(cmd, capture_output=True, text=True)
    return {"ok": p.returncode == 0, "err": p.stderr[-1000:], "out": out}


def read_end(out):
    path = os.path.join(out, "trace.jsonl")
    end = None
    if os.path.exists(path):
        for line in open(path, errors="replace"):
            try:
                e = json.loads(line)
            except json.JSONDecodeError:
                continue
            if e.get("Event") == "run_end":
                end = e
    return end or {}


def oracle(out):
    p = os.path.join(out, "stdout.txt")
    vals = []
    if os.path.exists(p):
        for line in open(p, errors="replace"):
            if line.startswith("M005SE_SUM="):
                vals.append(line.strip().split("=", 1)[1])
    return vals[-1] if vals else None


def control(jobs):
    tasks = [(c, os.path.join(RES, "controls", c)) for c in CTX]
    rows = []
    with cf.ThreadPoolExecutor(max_workers=jobs) as ex:
        futs = {ex.submit(run_one, c, "control", "CTRL", 0, 0, o): (c, o)
                for c, o in tasks}
        for f in cf.as_completed(futs):
            c, o = futs[f]
            r = f.result()
            end = read_end(o)
            n = end.get("eligible_total", 0)
            rows.append({"ContextID": c, "N": n, "oracle": oracle(o),
                         "ok": r["ok"], "path": o})
            print("control", c, "N", n, "oracle", oracle(o), flush=True)
    rows.sort(key=lambda r: r["ContextID"])
    with open(os.path.join(RES, "controls_R5.csv"), "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    json.dump(rows, open(os.path.join(RES, "controls_R5.json"), "w"),
              indent=2)
    return rows


def fault(jobs, controls):
    rows = []
    tasks = []
    for c in controls:
        n = c["N"]
        if n < 3:
            continue
        ords = [math.ceil(0.1 * n), math.ceil(0.5 * n), math.ceil(0.9 * n)]
        for t, k in zip(TIM, ords):
            o = os.path.join(RES, "faults", c["ContextID"] + "-" + t)
            tasks.append((c["ContextID"], t, k, n, o))
    with cf.ThreadPoolExecutor(max_workers=jobs) as ex:
        futs = {ex.submit(run_one, c, "fault", t, k, n, o):
                (c, t, k, n, o) for c, t, k, n, o in tasks}
        for f in cf.as_completed(futs):
            c, t, k, n, o = futs[f]
            r = f.result()
            end = read_end(o)
            rows.append({"ContextID": c, "TimingID": t, "N": n,
                         "Ordinal": k, "applied": end.get("applied_total"),
                         "consumed": end.get("consumed_total"),
                         "oracle": oracle(o), "ok": r["ok"], "path": o})
            print("fault", c, t, "K", k, "oracle", oracle(o),
                  "applied", end.get("applied_total"), flush=True)
    rows.sort(key=lambda r: (r["ContextID"], r["TimingID"]))
    with open(os.path.join(RES, "faults_R5.csv"), "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    json.dump(rows, open(os.path.join(RES, "faults_R5.json"), "w"), indent=2)
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("phase", choices=["control", "fault"])
    ap.add_argument("--jobs", type=int, default=5)
    ap.add_argument("--out-root", default=None)
    args = ap.parse_args()
    global RES
    if args.out_root:
        RES = os.path.abspath(args.out_root)
    os.makedirs(RES, exist_ok=True)
    if args.phase == "control":
        control(args.jobs)
    else:
        c = json.load(open(os.path.join(RES, "controls_R5.json")))
        fault(args.jobs, c)


if __name__ == "__main__":
    main()
