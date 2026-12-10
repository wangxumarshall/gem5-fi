#!/usr/bin/env python3
"""run_c05_count_only.py — 5 round-4 C05 count-only (fault-off) pre-scans."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ.setdefault("BPU_R4_RUNS_DIR", "/home/sdc/gem5-fi-BPU/round4/faults")
import bpu_driver_r4 as D
for m in ["BPU-M001", "BPU-M002", "BPU-M003", "BPU-M004", "BPU-M005"]:
    D.count_only(m, "C05")
