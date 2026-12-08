#!/usr/bin/env python3
import csv, json, os
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
status = json.load(open(os.path.join(ROOT, "campaign_status.json")))
chains = {c["SampleRunID"]: c for c in json.load(open(os.path.join(ROOT, "chains.json")))}
for r in status:
    c = chains.get(r.get("SampleRunID"))
    if c and r.get("Role") in ("fault", "pilot"):
        r["Terminal"] = c["Terminal"]
keys = ["SampleRunID", "ModelID", "ContextID", "TimingID", "Role",
        "FaultEnabled", "Selector", "TargetOrdinal", "GoldenN",
        "EligibleCount_this", "InjectionApplied", "AppliedEvents",
        "HoldCount", "CancelCount", "IEX_Observed", "IEX_Committed",
        "IEX_Squashed", "ReturnCode", "TimedOut", "GuestExit",
        "PairCount", "ElapsedSeconds", "Terminal", "BlockedReason",
        "TracePath", "IEXTracePath", "OutputDir", "ConfigSHA256",
        "ELF_SHA256", "BinarySHA256", "AttemptTimestamp"]
with open(os.path.join(ROOT, "campaign_status.csv"), "w", newline="") as f:
    w = csv.DictWriter(f, fieldnames=keys, extrasaction="ignore")
    w.writeheader()
    for r in status:
        w.writerow(r)
json.dump(status, open(os.path.join(ROOT, "campaign_status.json"), "w"), indent=2)
print("reclassified", len(status))
