#!/usr/bin/env python3
"""ISU 5x3 experiment driver.

Phases:
  smoke     one control + one fault for a selected model/context
  controls  run the 20 Model x Context fault-off golden/count-only runs
  faults    read controls, compute T01/T02/T03 ordinals, run the 60 faults
  all       controls + faults
"""
import argparse
import json
import math
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GEM5 = ROOT / "CHAOS/gem5/build/ARM/gem5.opt"
CONFIG = ROOT / "configs/se/isu_5x3.py"
WL = ROOT / "workloads/isu_5x3/build"
RES = ROOT / "results/ISU_5x3_Final"
sys.path.insert(0, str(ROOT / "scripts"))
import isu_oracle

MODELS = ["M001", "M002", "M003", "M004"]
CONTEXTS = ["C01", "C02", "C03", "C04", "C05"]
TIMINGS = ["T01", "T02", "T03"]
MW = {"M001": "W01", "M002": "W02", "M003": "W03", "M004": "W04"}


def elf(model, ctx):
    return WL / f"{MW[model].lower()}_{ctx.lower()}.elf"


def target_pc(model, ctx):
    out = subprocess.check_output(["/usr/bin/nm", str(elf(model, ctx))],
                                  text=True)
    for line in out.splitlines():
        parts = line.split()
        if parts and parts[-1] == "isu_target":
            return int(parts[0], 16)
    raise RuntimeError(f"no isu_target symbol in {elf(model, ctx)}")


def out_base(kind, model, ctx):
    return RES / kind / model / ctx


def trace_path(outdir):
    return Path(outdir) / "isu_trace.jsonl"


def count_eligible(trace):
    n = 0
    ids = []
    with open(trace, "r", errors="replace") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                ev = json.loads(line)
            except json.JSONDecodeError:
                continue
            if ev.get("event_type") == "eligible_event":
                n += 1
                ids.append(ev.get("event_id"))
    return n, ids


def run_gem5(run_id, model, ctx, timing, fault_enabled, event_skip,
             outdir, m004_pool=False, timeout=300):
    outdir = Path(outdir)
    if outdir.exists():
        shutil.rmtree(outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    cmd = [
        str(GEM5), f"--outdir={outdir}", str(CONFIG),
        f"--cmd={elf(model, ctx)}",
        f"--run-id={run_id}", f"--model={model}", f"--context={ctx}",
        f"--timing={timing}",
        f"--fault-id={run_id if fault_enabled else 'N/A'}",
        f"--target-pc=0x{target_pc(model, ctx):x}",
        "--trace",
    ]
    if fault_enabled:
        cmd += ["--fault-enabled", f"--event-skip={event_skip}"]
    else:
        cmd += ["--count-only"]
    if m004_pool or model == "M004":
        cmd += ["--m004-pool"]
    with open(outdir / "gem5.stdout", "w") as so, \
         open(outdir / "gem5.stderr", "w") as se:
        proc = subprocess.run(cmd, cwd=str(ROOT), stdout=so, stderr=se,
                              timeout=timeout)
    rc = proc.returncode
    (outdir / "command.txt").write_text(" ".join(cmd) + "\n")
    (outdir / "returncode.txt").write_text(str(rc) + "\n")
    return rc, outdir, cmd


def parse_app_result(outdir):
    p = Path(outdir) / "gem5.stdout"
    if not p.exists():
        return None
    vals = []
    for line in p.read_text(errors="replace").splitlines():
        s = line.strip()
        if len(s) == 16 and all(c in "0123456789abcdefABCDEF" for c in s):
            vals.append(s.upper())
    return vals[-1] if vals else None


def run_control(model, ctx):
    run_id = f"CTRL-ISU-{model}-{ctx}"
    outdir = out_base("04_Control_Baselines", model, ctx)
    rc, outdir, cmd = run_gem5(run_id, model, ctx, "N/A", False, 0, outdir)
    n = 0
    try:
        n, ids = count_eligible(trace_path(outdir))
    except FileNotFoundError:
        ids = []
    result = parse_app_result(outdir)
    exp = f"{isu_oracle.expected(MW[model], int(ctx[1:])):016X}"
    oracle_ok = (result == exp)
    rec = {
        "run_id": run_id, "model": model, "context": ctx,
        "outdir": str(outdir), "returncode": rc, "eligible_n": n,
        "eligible_event_ids": ids[:20], "app_result": result,
        "oracle_expected": exp, "oracle_ok": oracle_ok,
        "target_pc": f"0x{target_pc(model, ctx):x}",
        "command": " ".join(cmd),
    }
    (outdir / "control_summary.json").write_text(json.dumps(rec, indent=2))
    return rec


def ordinals(n):
    if n < 3:
        return None
    t = [math.ceil(0.1 * n), math.ceil(0.5 * n), math.ceil(0.9 * n)]
    t = [max(1, min(n, x)) for x in t]
    if len(set(t)) != 3:
        return None
    return t


def run_fault(model, ctx, timing, ordinal, ctrl):
    run_id = f"ISU-{model}-{ctx}-{timing}"
    outdir = out_base("06_Fault_Experiments", model, ctx) / timing
    rc, outdir, cmd = run_gem5(run_id, model, ctx, timing, True,
                               ordinal - 1, outdir)
    applied = 0
    skip = 0
    activation = None
    try:
        with open(trace_path(outdir), errors="replace") as f:
            for line in f:
                try:
                    ev = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if ev.get("event_type") == "fault_inject":
                    applied += 1
                elif ev.get("event_type") == "select_skip":
                    skip += 1
                elif ev.get("event_type") == "m004_activation":
                    activation = ev
    except FileNotFoundError:
        pass
    result = parse_app_result(outdir)
    exp = ctrl["oracle_expected"]
    oracle_ok = (result == exp)
    rec = {
        "run_id": run_id, "model": model, "context": ctx,
        "timing": timing, "ordinal": ordinal, "planned_ordinal": ordinal,
        "outdir": str(outdir), "returncode": rc,
        "fault_applied": applied, "skip_events": skip,
        "app_result": result, "control_result": ctrl["app_result"],
        "oracle_expected": exp, "oracle_ok": oracle_ok,
        "m004_activation": activation,
        "target_pc": f"0x{target_pc(model, ctx):x}",
        "command": " ".join(cmd),
    }
    (outdir / "fault_summary.json").write_text(json.dumps(rec, indent=2))
    return rec


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("phase", choices=["smoke", "controls", "faults", "all"])
    ap.add_argument("--model", default="M001", choices=MODELS)
    ap.add_argument("--context", default="C01", choices=CONTEXTS)
    ap.add_argument("--timing", default="T01", choices=TIMINGS)
    args = ap.parse_args()
    RES.mkdir(parents=True, exist_ok=True)

    if not GEM5.exists():
        sys.exit(f"missing gem5: {GEM5}")

    if args.phase == "smoke":
        c = run_control(args.model, args.context)
        print("control", json.dumps(c, indent=2))
        t = ordinals(c["eligible_n"])
        if not t:
            print("BLOCKED: N<3 or ordinals not distinct")
            return
        f = run_fault(args.model, args.context, args.timing, t[int(args.timing[1:])-1], c)
        print("fault", json.dumps(f, indent=2))
        return

    if args.phase in ("controls", "all"):
        ctrl = {}
        for m in MODELS:
            for c in CONTEXTS:
                rec = run_control(m, c)
                ctrl[(m, c)] = rec
                print(f"CONTROL {m} {c} N={rec['eligible_n']} "
                      f"oracle={rec['oracle_ok']} rc={rec['returncode']}")
        (RES / "04_Control_Baselines" / "controls_summary.json").write_text(
            json.dumps(list(ctrl.values()), indent=2))
    else:
        p = RES / "04_Control_Baselines" / "controls_summary.json"
        ctrl = {(r["model"], r["context"]): r
                for r in json.loads(p.read_text())}

    if args.phase in ("faults", "all"):
        rows = []
        for m in MODELS:
            for c in CONTEXTS:
                base = ctrl[(m, c)]
                t = ordinals(base["eligible_n"])
                if not t:
                    for timing in TIMINGS:
                        rows.append({"run_id": f"ISU-{m}-{c}-{timing}",
                                     "model": m, "context": c,
                                     "timing": timing, "status": "BLOCKED",
                                     "reason": f"N={base['eligible_n']} (<3 or non-distinct)"})
                    continue
                for timing, ordv in zip(TIMINGS, t):
                    rec = run_fault(m, c, timing, ordv, base)
                    rec["status"] = "DONE"
                    rows.append(rec)
                    print(f"FAULT {m} {c} {timing} ord={ordv} "
                          f"applied={rec['fault_applied']} "
                          f"oracle={rec['oracle_ok']} rc={rec['returncode']}")
        (RES / "06_Fault_Experiments" / "faults_summary.json").write_text(
            json.dumps(rows, indent=2))


if __name__ == "__main__":
    main()
