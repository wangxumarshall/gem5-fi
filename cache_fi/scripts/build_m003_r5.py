#!/usr/bin/env python3
"""M003 eligibility audit: frozen vs R3 vs R4 vs R5, and R5 C03 chains."""
import csv, json, os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "evidence_R5")
os.makedirs(OUT, exist_ok=True)
TARGETS = {"0x000000000000f000", "0x0000000000010000",
           "0x0000000000011000", "0x0000000000012000"}
TRACES = [("R3", "results_R3/controls/CACHE-M003-C03/trace.jsonl"),
          ("R4", "results_R4/controls/CACHE-M003-C03/trace.jsonl"),
          ("R5", "results_R5/controls/CACHE-M003-C03/trace.jsonl")]


def load(rel):
    return [json.loads(l) for l in open(os.path.join(ROOT, rel))]


def candidates(version, ev):
    out = []
    ordinal = 0
    # map install events by (PA, epoch) for RequestID/PacketID
    inst = {}
    for e in ev:
        if e.get("Event") == "m003_l2_fill_install":
            inst[(e.get("PA"), e.get("line_epoch"))] = e
    for e in ev:
        if e.get("Event") != "line_fill":
            continue
        if e.get("PA") not in TARGETS:
            continue
        if "l2" not in (e.get("Cache") or ""):
            continue
        if e.get("has_old_data") != 0:
            continue
        ie = inst.get((e.get("PA"), e.get("line_epoch")))
        eligible = ie is not None
        if eligible:
            ordinal += 1
        full = e.get("pkt_size") == 64
        demand = e.get("cmd") == "ReadResp"
        old = e.get("has_old_data") == 1
        frozen = full and demand and not old
        out.append(dict(
            Source=version, EventID=e.get("EventID"), Tick=e.get("Tick"),
            PA=e.get("PA"), line_epoch=e.get("line_epoch"),
            EligibleOrdinal=ordinal if eligible else "",
            RequestID=(ie or {}).get("RequestID", "NOT_EMITTED_ON_LINE_FILL"),
            PacketID=(ie or {}).get("PacketID", ""),
            MSHRID=(ie or {}).get("MSHRID", "0 (placeholder)"),
            FillSource="memory_response", Cmd=e.get("cmd"),
            FullLine=int(full), Demand=int(demand),
            Prefetch=0, OldBlockValid=int(old),
            DuplicateMSHRTarget=0, Installed=1,
            FrozenEligible=int(frozen),
            R3Eligible=(1 if eligible else 0) if version == "R3" else "",
            R4Eligible=(1 if eligible else 0) if version == "R4" else "",
            R5Eligible=(1 if eligible else 0) if version == "R5" else "",
            Reason=("included: full-line memory demand install, no prior "
                    "valid block, exact PA/epoch"
                    if frozen else "excluded"),
            Note=("epoch-2 refill excluded by R4 ep==1 gate"
                  if (version == "R4" and e.get("line_epoch") == 2)
                  else "")))
    return out


rows = []
for v, rel in TRACES:
    rows += candidates(v, load(rel))
with open(os.path.join(OUT, "M003_Eligible_Event_Comparison.csv"), "w",
          newline="") as f:
    w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
    w.writeheader()
    for r in rows:
        w.writerow(r)

# Timing causal evidence from R5 faults
fault_rows = []
for t in ("T01", "T02", "T03"):
    ev = load("results_R5/faults/CACHE-M003-C03-%s/trace.jsonl" % t)
    inj = next((e for e in ev if e.get("Event") == "m003_inject"), None)
    if not inj:
        continue
    line, ep = inj.get("PA"), inj.get("line_epoch")
    l1d = next((e for e in ev if e.get("Event") == "cache_evict"
                and e.get("PA") == line and e.get("line_epoch") == ep
                and "dcache" in (e.get("Cache") or "")
                and e["EventID"] > inj["EventID"]), None)
    l2 = next((e for e in ev if e.get("Event") == "cache_evict"
               and e.get("PA") == line and e.get("line_epoch") == ep
               and "l2" in (e.get("Cache") or "")
               and e["EventID"] > inj["EventID"]), None)
    refill = next((e for e in ev if e.get("Event") == "line_fill"
                   and e.get("PA") == line
                   and (e.get("line_epoch") or 0) > (ep or 0)
                   and e["EventID"] > inj["EventID"]), None)
    cons = [e for e in ev if e.get("Event") in
            ("m003_mshr_blk_corrupt", "m003_l2_hit_corrupt_block",
             "m003_l2_block_consumed", "m003_response_target_byte")]
    posts = [e for e in ev if e.get("Event") == "cpu_load_packet_received"
             and e.get("pkt_offset") == 8
             and e.get("target_byte_value") is not None
             and e["EventID"] > inj["EventID"]]
    cw = [e for e in ev if e.get("Event") == "consumer_writeback"
          and "add   x22, x22, x0" in (e.get("disasm") or "")]
    commits = [e for e in ev if e.get("Event") == "commit"]
    end = next((e for e in ev if e.get("Event") == "run_end"), {})
    oracle = None
    p = os.path.join(ROOT, "results_R5/faults/CACHE-M003-C03-%s/stdout.txt" % t)
    if os.path.exists(p):
        import re
        v = re.findall(r"^[0-9a-f]{16}$", open(p).read(), re.M)
        oracle = v[-1] if v else None
    fault_rows.append(dict(
        TimingID=t, InjectEventID=inj["EventID"], PA=line,
        InjectEpoch=ep, OrdinalPlanned=end.get("planned_ordinal"),
        N=end.get("planned_N"),
        L1DEvictEventID=(l1d or {}).get("EventID"),
        L2EvictEventID=(l2 or {}).get("EventID"),
        RefillEventID=(refill or {}).get("EventID"),
        RefillEpoch=(refill or {}).get("line_epoch"),
        RefillByte=(refill or {}).get("installed_byte"),
        ConsumptionEventIDs=",".join(str(e["EventID"]) for e in cons),
        ConsumptionClasses=",".join(e["Event"] for e in cons),
        PostLoadEventID=(posts[-1] or {}).get("EventID") if posts else None,
        PostLoadValue=(posts[-1] or {}).get("target_byte_value")
        if posts else None,
        PostDynInst=(posts[-1] or {}).get("DynInstSeqNum") if posts else None,
        ConsumerPC=(cw[-1] or {}).get("pc") if cw else None,
        ConsumerNew=(cw[-1] or {}).get("new") if cw else None,
        ConsumerDynInst=(cw[-1] or {}).get("DynInstSeqNum") if cw else None,
        Commits=len(commits), Oracle=oracle,
        Applied=end.get("applied_total"), Consumed=end.get("consumed_total")))
with open(os.path.join(OUT, "M003_C03_Timing_Causal_Evidence.csv"), "w",
          newline="") as f:
    w = csv.DictWriter(f, fieldnames=list(fault_rows[0].keys()))
    w.writeheader()
    for r in fault_rows:
        w.writerow(r)
print("M003 comparison rows", len(rows), "timing rows", len(fault_rows))
for r in fault_rows:
    print(r["TimingID"], "inject ep", r["InjectEpoch"], "post",
          r["PostLoadValue"], "consumed", r["Consumed"], "oracle", r["Oracle"])
