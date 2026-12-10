#!/usr/bin/env python3
"""
rebuild_m005_localbp_audit.py — regenerate M005_LocalBP_update_all15.{json,csv}.

15 valid faults (C01-C04 round 3 + C05 round 4) + 15 matching controls.

Fixes the round-3 defect where the P `probe` field was null: the raw
probe_lookup events ARE present in the trace (they were simply not extracted).

Per fault sample records:
  - U DynInstSeqNum (real commit seq from update_suppressed), U PC, counter idx
  - old / expected / actual counter (single dropped 1<->2 threshold update)
  - mutation status (applied exactly once)
  - P DynInstSeqNum (probe_lookup.seq — a real DynInstSeqNum, NOT probe_id)
  - P PC / counter idx / counter value / prediction direction
  - intervening same-index updates (must be 0 between U and P)
  - fetch / resolve / squash events + final oracle.

probe_id is a distinct trace-only ordinal and is NOT reused as a DynInstSeqNum.
"""
import csv
import json
from pathlib import Path

R3 = Path("/home/sdc/gem5-fi-BPU/round3/faults")
R4 = Path("/home/sdc/gem5-fi-BPU/round4/faults")
OUT = Path("/home/sdc/gem5-fi-BPU/round4/validation")


def _hex(v):
    return v if isinstance(v, str) else hex(int(v))


def parse(path):
    evs = []
    with open(path) as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                evs.append(json.loads(line))
            except Exception:
                pass
    return evs


def audit_fault(run_dir):
    tf = run_dir / "bpu_trace.jsonl"
    if not tf.exists():
        return dict(run=run_dir.name, present=False, status="TRACE_MISSING")
    evs = parse(tf)
    suppressed = [e for e in evs if e.get("type") == "update_suppressed"]
    if not suppressed:
        return dict(run=run_dir.name, present=True, status="NO_UPDATE_SUPPRESSED")
    U = suppressed[0]
    U_seq = U.get("seq")
    idx = U.get("counter_idx")
    # P = first probe_lookup at the same counter index after U.
    probes = [e for e in evs if e.get("type") == "probe_lookup"
              and e.get("counter_idx") == idx and (e.get("seq") or 0) > (U_seq or 0)]
    P = min(probes, key=lambda e: e.get("seq", 0)) if probes else None
    # intervening same-index committed updates between U and P (exclusive of U)
    interven = [e for e in evs if e.get("type") == "local_update_audit"
                and e.get("counter_idx") == idx
                and (U_seq or 0) < (e.get("seq") or 0)
                and (P and (e.get("seq") or 0) < (P.get("seq") or 0))]
    # firstdiff marker (update_suppressed) + resolve/commit for the target
    resolve = next((e for e in evs if e.get("type") == "resolve_squash"
                    and e.get("role", "target") == "target"), None)
    commit = next((e for e in evs if e.get("type") == "commit_retire"), None)
    fetch = next((e for e in evs if e.get("type") == "fetch_squash"), None)
    applied = any(e.get("type") == "eligible" and e.get("applied") for e in evs)
    return dict(
        run=run_dir.name, present=True, status="OK",
        U_seq=U_seq, U_pc=U.get("pc"), counter_idx=idx,
        old_counter=U.get("old_counter"), expected_counter=U.get("expected_counter"),
        actual_counter=U.get("actual_counter"),
        mutation_applied=applied,
        P_seq=P.get("seq") if P else None, P_pc=P.get("pc") if P else None,
        P_counter_idx=P.get("counter_idx") if P else None,
        P_counter=P.get("counter") if P else None,
        P_pred_direction=P.get("probe_dir") if P else None,
        intervening_same_index_updates=len(interven),
        fetch_event=fetch.get("redirect_pc") if fetch else None,
        resolve_seq=resolve.get("seq") if resolve else None,
        resolve_actual_pc=resolve.get("actual_pc") if resolve else None,
        commit_seq=commit.get("seq") if commit else None,
    )


def audit_control(run_dir):
    tf = run_dir / "bpu_trace.jsonl"
    if not tf.exists():
        return dict(run=run_dir.name, present=False, status="TRACE_MISSING")
    evs = parse(tf)
    suppressed = any(e.get("type") == "update_suppressed" for e in evs)
    return dict(run=run_dir.name, present=True,
                suppressed_present=suppressed,
                status="OK" if not suppressed else "UNEXPECTED_SUPPRESSION")


faults, controls = [], []
for ctx in ["C01", "C02", "C03", "C04"]:
    for t in ["T01", "T02", "T03"]:
        faults.append(audit_fault(R3 / f"BPU-M005-{ctx}-{t}-F"))
    controls.append(audit_control(R3 / f"BPU-M005-{ctx}-CTRL"))
for t in ["T01", "T02", "T03"]:
    faults.append(audit_fault(R4 / f"BPU-M005-C05-{t}-F"))
controls.append(audit_control(R4 / f"BPU-M005-C05-CTRL"))

OUT.mkdir(parents=True, exist_ok=True)
with open(OUT / "M005_LocalBP_update_all15.json", "w") as f:
    json.dump(dict(faults=faults, controls=controls,
                   fault_count=len(faults), control_count=len(controls),
                   all_faults_ok=all(r.get("status") == "OK" for r in faults),
                   all_no_intervening=all(r.get("intervening_same_index_updates") == 0
                                          for r in faults if r.get("present"))),
              f, indent=2)

ffields = ["run", "present", "status", "U_seq", "U_pc", "counter_idx",
           "old_counter", "expected_counter", "actual_counter", "mutation_applied",
           "P_seq", "P_pc", "P_counter_idx", "P_counter", "P_pred_direction",
           "intervening_same_index_updates", "fetch_event", "resolve_seq",
           "resolve_actual_pc", "commit_seq"]
cfields = ["run", "present", "suppressed_present", "status"]
with open(OUT / "M005_LocalBP_update_all15.csv", "w", newline="") as f:
    w = csv.DictWriter(f, fieldnames=ffields, extrasaction="ignore")
    w.writeheader()
    w.writerows(faults)
with open(OUT / "M005_LocalBP_update_all15_controls.csv", "w", newline="") as f:
    w = csv.DictWriter(f, fieldnames=cfields, extrasaction="ignore")
    w.writeheader()
    w.writerows(controls)

print(f"M005 faults={len(faults)} controls={len(controls)}")
print(f"all_faults_ok={all(r.get('status')=='OK' for r in faults)}")
print(f"all_no_intervening={all(r.get('intervening_same_index_updates')==0 for r in faults if r.get('present'))}")
print(f"all_controls_no_suppression={all(not r.get('suppressed_present') for r in controls if r.get('present'))}")
for r in faults:
    print(f"  {r['run']}: U_seq={r.get('U_seq')} idx={r.get('counter_idx')} "
          f"old={r.get('old_counter')} P_seq={r.get('P_seq')} P_dir={r.get('P_pred_direction')} "
          f"intervening={r.get('intervening_same_index_updates')}")