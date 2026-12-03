#!/usr/bin/env python3
"""Create the R5 execution-status workbook (does not touch frozen Excel)."""
import csv
import os
import openpyxl
from openpyxl.styles import Font

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EV = os.path.join(ROOT, "evidence_R5")
OUT = os.path.join(ROOT, "gem5-fi-Cache_Coherence-R5-Execution-Status.xlsx")


def rows(name):
    p = os.path.join(EV, name)
    return list(csv.DictReader(open(p))) if os.path.exists(p) else []


def sheet(wb, title, header, data, first=False):
    ws = wb.active if first else wb.create_sheet(title)
    if first:
        ws.title = title
    ws.append(header)
    for c in ws[1]:
        c.font = Font(bold=True)
    for r in data:
        ws.append(r)


wb = openpyxl.Workbook()
sheet(wb, "R5_Summary", ["Model", "Verified", "Partial", "Blocked", "Note"], [
    ["CACHE-M001", 15, 0, 0, "R3 baseline, unchanged"],
    ["CACHE-M002", 15, 0, 0, "unchanged"],
    ["CACHE-M003", 15, 0, 0, "C03 rerun; T03 epoch-2 SDC chain"],
    ["CACHE-M004 frozen", 12, 0, 3, "C03 BLOCKED_NO_LEGAL_CANCEL"],
    ["CACHE-M004 C03-SW", 4, 0, 0,
     "supplement: app-output masked, memory corrupted"],
    ["CACHE-M005 SE", 20, 0, 0, "5 controls + 15 faults, candidate platform"],
    ["CACHE-M005 FS", 0, 0, 15, "BLOCKED_PENDING_O3_RESTORE"],
    ["CACHE-M006", 15, 0, 0, "unchanged"],
], first=True)

m3 = rows("M003_C03_Timing_Causal_Evidence.csv")
sheet(wb, "M003_R5", ["Timing", "N", "Ordinal", "InjectEpoch", "PostValue",
                      "Consumed", "Oracle"],
      [[r["TimingID"], r["N"], r["OrdinalPlanned"], r["InjectEpoch"],
        r["PostLoadValue"], r["Consumed"], r["Oracle"]] for r in m3])

m4 = rows("M004_C03_SW_Memory_vs_Application.csv")
sheet(wb, "M004_R5", ["Timing", "FaultLine", "ControlOracle", "FaultOracle",
                      "MemoryCorrupted", "AppOutputDifferent", "Class"],
      [[r["TimingID"], r["FaultLine"], r["ControlOracle"], r["FaultOracle"],
        r["MemoryCorrupted"], r["ApplicationOutputDifferent"],
        r["Classification"]] for r in m4])

m5 = rows("M005_SE_Formal_Candidate_Status.csv")
sheet(wb, "M005_SE_R5", ["Kind", "Context", "Timing", "N", "Ordinal",
                         "Applied", "Consumed", "Oracle", "Class"],
      [[r.get("Kind", ""), r["ContextID"], r["TimingID"], r["N"],
        r["Ordinal"], r["Applied"], r["Consumed"], r["Oracle"],
        r["Classification"]] for r in m5])

fs = [[c, "CTRL/T01-T03", "N/A", "BLOCKED_PENDING_O3_RESTORE",
       "no FS Control/Fault"] for c in
      ("C01", "C02", "C03", "C04", "C05")]
sheet(wb, "M005_FS_R5", ["Context", "Timings", "N", "Status", "Note"], fs)

sheet(wb, "R5_Changes", ["Item", "Status", "Evidence"], [
    ["M003 eligibility restored (epoch 2 legal)", "FIXED",
     "M003_Eligibility_R3_R4_R5_Audit.md"],
    ["M003 C03 rerun N=8 K=1/4/8", "VERIFIED",
     "results_R5/faults/CACHE-M003-C03-T0{1,2,3}"],
    ["M004 C03 hardware cancel", "BLOCKED_NO_LEGAL_CANCEL",
     "M004_C03_Hardware_Cancel_Status.md"],
    ["M004 C03-SW supplement", "VERIFIED_COMPLETE_SUPPLEMENT",
     "M004_C03_SW_Propagation_Evidence.csv"],
    ["M005 SE gates A/B/C", "PASS", "M005_Pilot_Gate_Report.md"],
    ["M005 SE 5x3 candidate", "VERIFIED_COMPLETE_SE",
     "M005_SE_Formal_Candidate_Status.csv"],
    ["M005 FS", "BLOCKED_PENDING_O3_RESTORE",
     "M005_FS_Remaining_Blockers.md"],
])

wb.save(OUT)
print("wrote", OUT)
