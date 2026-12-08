#!/usr/bin/env python3
import csv, hashlib, json, os, collections
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STATUS = json.load(open(os.path.join(ROOT, "campaign_status.json")))
# Paths in campaign_status are relative to ROOT so the archive can be relocated.
def _resolve(p):
    if not p:
        return p
    return p if os.path.isabs(p) else os.path.join(ROOT, p)
# BINARY_SHA256 is build provenance, not functional configuration: a rebuilt
# (byte-equivalent-in-behaviour) gem5 must not flip the pairing verdict.
EXCL = ("TIMING_ID", "SELECT_ORDINAL", "SELECTOR_MODE", "FAULT_ENABLED", "RUN_ID", "SAMPLE_ID",
        "PAIR_ID", "TRACE_FILE", "CALIBRATED_N", "SKIP_FIRST", "MAX_COUNT", "BINARY_SHA256")
def functional(env):
    d = {}
    for k, v in env.items():
        if k.startswith("IEX_"):
            continue
        if any(x in k for x in EXCL):
            continue
        d[k] = v
    return hashlib.sha256(json.dumps(d, sort_keys=True).encode()).hexdigest()
rows = []
by = collections.defaultdict(list)
for r in STATUS:
    d = _resolve(os.path.join(r.get("OutputDir", ""), "config_env.json"))
    if not os.path.exists(d):
        continue
    env = json.load(open(d))
    h = functional(env)
    r["FunctionalConfigSHA256"] = h
    by[(r["ModelID"], r["ContextID"])].append((r, h))
for (m, c), xs in sorted(by.items()):
    hs = {h for _, h in xs}
    rows.append({"ModelID": m, "ContextID": c, "Runs": len(xs),
                 "UniqueFunctionalHashes": len(hs),
                 "FunctionalConfigSHA256": sorted(hs)[0],
                 "PairMatch": "PASS" if len(hs) == 1 else "FAIL"})
with open(os.path.join(ROOT, "control_pairing.csv"), "w", newline="") as f:
    w = csv.DictWriter(f, fieldnames=list(rows[0].keys())); w.writeheader(); w.writerows(rows)
json.dump(rows, open(os.path.join(ROOT, "control_pairing.json"), "w"), indent=2)
keys = ["SampleRunID", "ModelID", "ContextID", "TimingID", "Role",
        "FaultEnabled", "Selector", "TargetOrdinal", "GoldenN",
        "EligibleCount_this", "InjectionApplied", "AppliedEvents",
        "HoldCount", "CancelCount", "IEX_Observed", "IEX_Committed",
        "IEX_Squashed", "ReturnCode", "TimedOut", "GuestExit",
        "PairCount", "ElapsedSeconds", "Terminal", "BlockedReason",
        "TracePath", "IEXTracePath", "OutputDir", "ConfigSHA256",
        "FunctionalConfigSHA256", "ELF_SHA256", "BinarySHA256",
        "AttemptTimestamp"]
with open(os.path.join(ROOT, "campaign_status.csv"), "w", newline="") as f:
    w = csv.DictWriter(f, fieldnames=keys, extrasaction="ignore"); w.writeheader()
    for r in STATUS: w.writerow(r)
json.dump(STATUS, open(os.path.join(ROOT, "campaign_status.json"), "w"), indent=2)
print("pairing rows", len(rows), "all", all(r["PairMatch"] == "PASS" for r in rows))
for r in rows:
    if r["PairMatch"] != "PASS": print("FAIL", r)
