#!/usr/bin/env python3
"""Build the R5 dual-core O3 SE M005 status and propagation evidence."""
import csv
import json
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "evidence_R5")
RES = os.path.join(ROOT, "results_R5", "m005_se")
os.makedirs(OUT, exist_ok=True)
CTX = ["C01", "C02", "C03", "C04", "C05"]
TIM = ["T01", "T02", "T03"]


def load(p):
    return [json.loads(l) for l in open(p)]


def oracle(path):
    p = os.path.join(path, "stdout.txt")
    v = []
    if os.path.exists(p):
        for line in open(p):
            if line.startswith("M005SE_SUM="):
                v.append(line.strip().split("=", 1)[1])
    return v[-1] if v else None


def find_post(ev, skip, pa):
    return [e for e in ev if e.get("Event") == "cpu_load_packet_received"
            and e.get("PA") == pa and e["EventID"] > skip["EventID"]]


def chain(path, reader_core):
    ev = load(os.path.join(path, "trace.jsonl"))
    skip = next((e for e in ev if e.get("Event") == "m005_inject_skip"), None)
    if not skip:
        return None
    elig = next((e for e in ev
                 if e.get("EventID") == skip.get("ParentEventID")), {})
    pa = skip["PA"]
    post = find_post(ev, skip, pa)
    pl = post[0] if post else None
    rdc = "system.cpu%d.dcache" % reader_core
    rl2 = "system.cpu%d.l2" % reader_core
    lwb = next((e for e in ev if e.get("Event") == "load_result_writeback"
                and pl and e.get("DynInstSeqNum") == pl.get("DynInstSeqNum")),
               None)
    dpr = (lwb or {}).get("dest_phys_reg")
    cons = next((e for e in ev if e.get("Event") == "cpu_src_read"
                 and e["EventID"] > (lwb or {}).get("EventID", 0)
                 and e.get("src_phys_reg") == dpr), None)
    cwb = next((e for e in ev if e.get("Event") == "consumer_writeback"
                and cons and e.get("DynInstSeqNum") == cons.get("DynInstSeqNum")),
               None)
    lim = (pl or {}).get("EventID", 1 << 62)
    ev1 = next((e for e in ev if e.get("Event") == "cache_evict"
                and e.get("PA") == pa and e.get("Cache") == rdc
                and skip["EventID"] < e["EventID"] < lim), None)
    base = (ev1 or skip)["EventID"]
    fi2 = next((e for e in ev if e.get("Event") == "line_fill"
                and e.get("PA") == pa and e.get("Cache") == rl2
                and base < e["EventID"] < lim), None)
    fi1 = next((e for e in ev if e.get("Event") == "line_fill"
                and e.get("PA") == pa and e.get("Cache") == rdc
                and base < e["EventID"] < lim), None)
    return dict(
        SkipEventID=skip.get("EventID"), SkipPA=pa,
        SnoopTxnID=skip.get("SnoopTxnID"), RequestID=skip.get("RequestID"),
        OldWord=elig.get("old_word"),
        ReaderValidBefore=elig.get("reader_valid_before"),
        ReaderDirty=elig.get("reader_dirty"),
        ReaderWritable=elig.get("reader_writable"),
        PostLoadEventID=(pl or {}).get("EventID"),
        PostLoadPC=(pl or {}).get("pc"),
        PostLoadDynInst=(pl or {}).get("DynInstSeqNum"),
        PostLoadCPUID=(pl or {}).get("cpuId"),
        PostDestPhys=dpr, PostValue=(lwb or {}).get("new"),
        PostWBEventID=(lwb or {}).get("EventID"),
        ConsumerEventID=(cons or {}).get("EventID"),
        ConsumerPC=(cons or {}).get("pc"),
        ConsumerValue=(cons or {}).get("src_value"),
        ConsumerWBEventID=(cwb or {}).get("EventID"),
        ConsumerWBNew=(cwb or {}).get("new"),
        EvictEventID=(ev1 or {}).get("EventID"),
        EvictTick=(ev1 or {}).get("Tick"),
        RefillL2EventID=(fi2 or {}).get("EventID"),
        RefillL2Epoch=(fi2 or {}).get("line_epoch"),
        RefillL1DEventID=(fi1 or {}).get("EventID"),
        RefillL1DEpoch=(fi1 or {}).get("line_epoch"))


rows = []
status = []
ctrl_oracle = {c: oracle(os.path.join(RES, "controls", c)) for c in CTX}
for c in CTX:
    cen = next((e for e in load(os.path.join(
        RES, "controls", c, "trace.jsonl")) if e.get("Event") == "run_end"), {})
    status.append(dict(Platform="SE", Kind="control", ContextID=c,
                       TimingID="CTRL", N=cen.get("eligible_total"),
                       Ordinal=0, Applied=cen.get("applied_total"),
                       Consumed=cen.get("consumed_total"),
                       Oracle=ctrl_oracle[c], ControlOracle=ctrl_oracle[c],
                       OracleEqual="N_A", Classification="CONTROL_BASELINE",
                       Path=os.path.join(RES, "controls", c)))
    for t in TIM:
        p = os.path.join(RES, "faults", c + "-" + t)
        ev = load(os.path.join(p, "trace.jsonl"))
        end = next((e for e in ev if e.get("Event") == "run_end"), {})
        rc = {"C01": 0, "C02": 0, "C03": 0, "C04": 0, "C05": 0}[c]
        ch = chain(p, rc)
        orc = oracle(p)
        eq = orc == ctrl_oracle[c]
        post_stale = ch and ch.get("PostValue") == ch.get("OldWord")
        if c == "C03" and ch and not post_stale and eq:
            cls = "PROVEN_MASKED"
        elif post_stale and not eq:
            cls = "SDC"
        elif eq:
            cls = "MASKED_UNPROVEN"
        else:
            cls = "PARTIAL_EVIDENCE"
        row = dict(Platform="SE", ContextID=c, TimingID=t,
                   N=end.get("planned_N"), Ordinal=end.get("planned_ordinal"),
                   Applied=end.get("applied_total"),
                   Consumed=end.get("consumed_total"), Oracle=orc,
                   ControlOracle=ctrl_oracle[c],
                   OracleEqual=("TRUE" if eq else "FALSE"),
                   Classification=cls, Path=p)
        rows.append({**row, **(ch or {})})
        status.append(row)

with open(os.path.join(OUT, "M005_Snoop_Epoch_Propagation.csv"), "w",
          newline="") as f:
    w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
    w.writeheader()
    w.writerows(rows)
with open(os.path.join(OUT, "M005_SE_Formal_Candidate_Status.csv"), "w",
          newline="") as f:
    w = csv.DictWriter(f, fieldnames=list(status[0].keys()))
    w.writeheader()
    w.writerows(status)
print("propagation rows", len(rows), "status rows", len(status))
for r in rows:
    print(r["ContextID"], r["TimingID"], "post", r.get("PostValue"),
          "old", r.get("OldWord"), "evict", bool(r.get("EvictEventID")),
          "refill2", bool(r.get("RefillL2EventID")),
          "oracle", r["Oracle"], r["Classification"])
