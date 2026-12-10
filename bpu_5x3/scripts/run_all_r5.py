#!/usr/bin/env python3
"""Round-5 M004-C05 RAS sidecar repair run.

Re-runs ONLY M004-C05 (count-only + control + 3 faults) with the fixed RAS
sidecar, using new -R5 sample-run IDs. The 67 other valid faults and all other
contexts are NOT re-run.
"""
import json, os, sys
from pathlib import Path

sys.path.insert(0, "/home/sdc/gem5-fi-BPU/round4/scripts")
os.environ.setdefault("BPU_R4_RUNS_DIR", "/home/sdc/gem5-fi-BPU/round5/faults")
os.environ.setdefault("BPU_SAMPLE_SUFFIX", "-R5")

import bpu_driver_r4 as D

m = "BPU-M004"
c = "C05"
summ = D.count_only(m, c)
ctrl = D.control(m, c)
entry = dict(summ=summ, control=ctrl, faults={})
if summ.get("distinct"):
    for t, o in (("T01", summ["t01"]), ("T02", summ["t02"]),
                 ("T03", summ["t03"])):
        entry["faults"][t] = D.fault(m, c, t, o)
else:
    entry["status"] = "BLOCKED_NO_ELIGIBLE_EVENT"

out = Path(os.environ["BPU_R4_RUNS_DIR"]) / f"{m}-{c}-R5" / "results.json"
out.parent.mkdir(parents=True, exist_ok=True)
out.write_text(json.dumps(entry, indent=2))
f = {t: e.get("terminal") for t, e in entry["faults"].items()}
print(f"{m}-{c}: N={summ.get('N')} ctrl={ctrl['terminal']} faults={f}", flush=True)
print("DONE", flush=True)
