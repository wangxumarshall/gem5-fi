#!/usr/bin/env python3
"""Round-4 C05-only run: count-only + control + fault for all 5 models (C05).

Executes exactly 25 gem5 runs:
  5 x count-only (COUNT) + 5 x control (CTRL) + 15 x fault (T01/T02/T03).

Only C05 is re-run in round 4. The 57 non-C05 faults from round 3 are NOT
re-run (their round-3 traces are re-audited by the new validator instead).
"""
import json, os, sys
from pathlib import Path

sys.path.insert(0, "/home/sdc/gem5-fi-BPU/round4/scripts")
os.environ.setdefault("BPU_R4_RUNS_DIR", "/home/sdc/gem5-fi-BPU/round4/faults")

import bpu_driver_r4 as D

MODELS = ["BPU-M001", "BPU-M002", "BPU-M003", "BPU-M004", "BPU-M005"]
CTX = "C05"

results = {}
for m in MODELS:
    key = f"{m}-{CTX}"
    summ = D.count_only(m, CTX)
    ctrl = D.control(m, CTX)
    entry = dict(summ=summ, control=ctrl, faults={})
    if summ.get("distinct"):
        for t, o in (("T01", summ["t01"]), ("T02", summ["t02"]),
                     ("T03", summ["t03"])):
            entry["faults"][t] = D.fault(m, CTX, t, o)
    else:
        entry["status"] = "BLOCKED_NO_ELIGIBLE_EVENT"
    results[key] = entry
    out = Path(os.environ["BPU_R4_RUNS_DIR"]) / key / "results.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(entry, indent=2))
    f = {t: e.get("terminal") for t, e in entry["faults"].items()}
    print(f"{key}: N={summ.get('N')} ctrl={ctrl['terminal']} faults={f}",
          flush=True)

Path(os.environ["BPU_R4_RUNS_DIR"]) / "_full_results_r4.json".write_text(
    json.dumps(results, indent=2))
print("DONE", flush=True)
