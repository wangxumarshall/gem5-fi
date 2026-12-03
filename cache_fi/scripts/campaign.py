#!/usr/bin/env python3
"""Run controls and 5x3 fault candidates for the SE cache models."""
import argparse
import concurrent.futures as cf
import csv
import json
import math
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TAG = "R3"
RES = os.path.join(ROOT, "results_" + TAG)
PY = sys.executable
RUN = os.path.join(ROOT, "scripts", "run_one.py")
CTX = ["C01", "C02", "C03", "C04", "C05"]
TIMING = ["T01", "T02", "T03"]
SE_MODELS = ["CACHE-M001", "CACHE-M002", "CACHE-M003",
             "CACHE-M004", "CACHE-M006"]


def run_sample(model, ctx, mode, out, timing="CTRL", ordinal=0, n=0):
    os.makedirs(out, exist_ok=True)
    cmd = [PY, RUN, "--model", model, "--context", ctx,
           "--mode", mode, "--out", out, "--timing", timing,
           "--ordinal", str(ordinal), "--n", str(n), "--tag=" + TAG]
    p = subprocess.run(cmd, capture_output=True, text=True)
    if p.returncode:
        return {"ok": False, "err": p.stderr[-2000:], "out": out}
    return {"ok": True, "out": out}


def read_eligible(out):
    path = os.path.join(out, "trace.jsonl")
    n = 0
    end = None
    if not os.path.exists(path):
        return 0, None, 0
    with open(path, errors="replace") as f:
        for line in f:
            try:
                e = json.loads(line)
            except json.JSONDecodeError:
                continue
            if e.get("eligible") == 1:
                n += 1
            if e.get("Event") == "run_end":
                end = e
    if end:
        return end.get("eligible_total", n), end, n
    return n, end, n


def control_all(jobs):
    tasks = []
    for m in SE_MODELS:
        for c in CTX:
            out = os.path.join(RES, "controls", "%s-%s" % (m, c))
            tasks.append((m, c, out))
    rows = []
    with cf.ThreadPoolExecutor(max_workers=jobs) as ex:
        futs = {ex.submit(run_sample, m, c, "control", out): (m, c, out)
                for m, c, out in tasks}
        for fut in cf.as_completed(futs):
            m, c, out = futs[fut]
            r = fut.result()
            n, end, cnt = read_eligible(out)
            rows.append({"ModelID": m, "ContextID": c, "N": n,
                         "run_end": end, "ok": r["ok"], "out": out})
            print("control", m, c, "N=", n, "ok=", r["ok"], flush=True)
    rows.sort(key=lambda r: (r["ModelID"], r["ContextID"]))
    with open(os.path.join(RES, "controls_" + TAG + ".csv"), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["ModelID", "ContextID", "N", "T01", "T02", "T03",
                    "run_end", "ok", "path"])
        for r in rows:
            n = r["N"]
            if n >= 3:
                t = [math.ceil(0.1 * n), math.ceil(0.5 * n),
                     math.ceil(0.9 * n)]
            else:
                t = [None, None, None]
            r["ordinals"] = t
            w.writerow([r["ModelID"], r["ContextID"], n] + t +
                       [json.dumps(r["run_end"]), r["ok"], r["out"]])
    json.dump(rows, open(os.path.join(RES, "controls_" + TAG + ".json"), "w"), indent=2)
    return rows


def fault_all(jobs, controls):
    cmap = {(r["ModelID"], r["ContextID"]): r for r in controls}
    tasks = []
    for m in SE_MODELS:
        for c in CTX:
            cr = cmap[(m, c)]
            for ti, t in enumerate(TIMING):
                out = os.path.join(RES, "faults", "%s-%s-%s" % (m, c, t))
                if cr["N"] >= 3 and cr["ordinals"][0] is not None:
                    tasks.append((m, c, t, out, cr["N"],
                                  cr["ordinals"][ti]))
    rows = []
    with cf.ThreadPoolExecutor(max_workers=jobs) as ex:
        futs = {ex.submit(run_sample, m, c, "fault", out, t,
                          ordn, n): (m, c, t, out, n, ordn)
                for m, c, t, out, n, ordn in tasks}
        for fut in cf.as_completed(futs):
            m, c, t, out, n, ordn = futs[fut]
            r = fut.result()
            ne, end, cnt = read_eligible(out)
            rows.append({"ModelID": m, "ContextID": c, "TimingID": t,
                         "planned_N": n, "planned_ordinal": ordn,
                         "actual_N": ne, "run_end": end,
                         "ok": r["ok"], "path": out})
            print("fault", m, c, t, "N=", ne, "K=", ordn,
                  "ok=", r["ok"], flush=True)
    rows.sort(key=lambda r: (r["ModelID"], r["ContextID"], r["TimingID"]))
    with open(os.path.join(RES, "faults_" + TAG + ".csv"), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["ModelID", "ContextID", "TimingID", "planned_N",
                    "planned_ordinal", "actual_N", "run_end", "ok",
                    "path"])
        for r in rows:
            w.writerow([r["ModelID"], r["ContextID"], r["TimingID"],
                        r["planned_N"], r["planned_ordinal"],
                        r["actual_N"], json.dumps(r["run_end"]), r["ok"],
                        r["path"]])
    json.dump(rows, open(os.path.join(RES, "faults_" + TAG + ".json"), "w"), indent=2)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("phase", choices=["control", "fault"])
    ap.add_argument("--jobs", type=int, default=8)
    ap.add_argument("--tag", default="R3")
    ap.add_argument("--models", default="")
    ap.add_argument("--contexts", default="")
    args = ap.parse_args()
    global TAG, RES, SE_MODELS, CTX
    TAG = args.tag
    RES = os.path.join(ROOT, "results_" + TAG)
    if args.models:
        SE_MODELS = [m for m in SE_MODELS if m in args.models.split(",")]
    if args.contexts:
        CTX = [c for c in CTX if c in args.contexts.split(",")]
    os.makedirs(RES, exist_ok=True)
    if args.phase == "control":
        control_all(args.jobs)
    else:
        rows = json.load(open(os.path.join(RES, "controls_" + TAG + ".json")))
        fault_all(args.jobs, rows)


if __name__ == "__main__":
    main()
