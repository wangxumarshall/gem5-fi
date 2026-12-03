#!/usr/bin/env python3
"""Create the R4 execution-status workbook (does not touch the R3 workbook)."""
import json
import os
import openpyxl
from openpyxl.styles import Font

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "gem5-fi-Cache_Coherence-R4-Execution-Status.xlsx")

wb = openpyxl.Workbook()
ws = wb.active
ws.title = "R4_Summary"
rows = [
    ["Model", "R3 verified", "R4 supplement", "Final verified",
     "Final partial", "Final blocked", "Note"],
    ["CACHE-M001", 15, "not rerun", 15, 0, 0, "accepted baseline"],
    ["CACHE-M002", 15, "not rerun", 15, 0, 0, "accepted baseline"],
    ["CACHE-M003", 14, "C03 T03 fixed + 3 timings", 15, 0, 0,
     "eligible predicate = first L2 install"],
    ["CACHE-M004", 12, "C03 feasibility audit + pilot", 12, 0, 3,
     "BLOCKED_NO_LEGAL_CANCEL"],
    ["CACHE-M005", 0, "workload/config/restore work", 0, 0, 15,
     "BLOCKED_PENDING_O3_RESTORE unless FS samples complete"],
    ["CACHE-M006", 15, "not rerun", 15, 0, 0, "accepted baseline"],
]
for r in rows:
    ws.append(r)
for c in ws[1]:
    c.font = Font(bold=True)

ws = wb.create_sheet("M003_C03_R4")
ws.append(["SampleRunID", "Timing", "N", "Ordinal", "Oracle",
           "Classification", "Evidence"])
for r in [
    ("CACHE-M003-C03-CTRL-R4", "CTRL", 4, 0, "0000000000000000",
     "CONTROL_BASELINE", "results_R4/controls/CACHE-M003-C03"),
    ("CACHE-M003-C03-T01-R4", "T01", 4, 1, "0000000000000000",
     "PROVEN_MASKED", "results_R4/faults/CACHE-M003-C03-T01"),
    ("CACHE-M003-C03-T02-R4", "T02", 4, 2, "0000000000000000",
     "PROVEN_MASKED", "results_R4/faults/CACHE-M003-C03-T02"),
    ("CACHE-M003-C03-T03-R4", "T03", 4, 4, "0000000000000000",
     "PROVEN_MASKED", "results_R4/faults/CACHE-M003-C03-T03"),
]:
    ws.append(list(r))
for c in ws[1]:
    c.font = Font(bold=True)

ws = wb.create_sheet("M004_C03_R4")
ws.append(["Item", "Status", "Evidence"])
for r in [
    ("Source feasibility audit", "COMPLETE",
     "evidence_R4/M004_WriteBuffer_Legal_Cancel_Audit_R4.md"),
    ("Dual-core SE pilot control", "COMPLETE",
     "results_R4/m004_pilot/control"),
    ("Dual-core SE pilot fault", "COMPLETE",
     "results_R4/m004_pilot/fault_k1"),
    ("Legal pre-visible cancel", "BLOCKED_NO_LEGAL_CANCEL",
     "0/273 writeback episodes overlapped any snoop"),
    ("R3 C03 direct propagation", "RETAINED", "results_R3/faults/"),
]:
    ws.append(list(r))
for c in ws[1]:
    c.font = Font(bold=True)

ws = wb.create_sheet("M005_R4")
ws.append(["Context", "Control", "T01", "T02", "T03", "N",
           "Ordinals", "Status", "Evidence"])
for ctx in ["C01", "C02", "C03", "C04", "C05"]:
    ws.append([ctx, "PENDING", "PENDING", "PENDING", "PENDING", "N_A",
               "N_A", "BLOCKED_PENDING_O3_RESTORE",
               "evidence_R4/M005_R4_Restore_And_Topology_Analysis.md"])
for c in ws[1]:
    c.font = Font(bold=True)

ws = wb.create_sheet("R4_Actions")
for line in open(os.path.join(ROOT, "evidence_R4",
                              "R4_Corrective_Action_Matrix.csv")):
    ws.append([x.strip() for x in line.strip().split(",", 2)])
for c in ws[1]:
    c.font = Font(bold=True)

wb.save(OUT)
print("wrote", OUT)
