#!/usr/bin/env python3
"""run_c05_faults.py — 15 round-4 C05 faults (T01/T02/T03 from each count N)."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ.setdefault("BPU_R4_RUNS_DIR", "/home/sdc/gem5-fi-BPU/round4/faults")
import bpu_driver_r4 as D
for m in ["BPU-M001", "BPU-M002", "BPU-M003", "BPU-M004", "BPU-M005"]:
    s = D.count_only(m, "C05")
    if s.get("distinct"):
        for t, o in (("T01", s["t01"]), ("T02", s["t02"]), ("T03", s["t03"])):
            D.fault(m, "C05", t, o)
