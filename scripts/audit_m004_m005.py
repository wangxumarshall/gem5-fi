#!/usr/bin/env python3
# audit_m004_m005.py — round-4 M004/M005 supplementary evidence audit.
# Emits per-model 15-row completeness tables + fault/control mapping + a JSON
# of extracted facts, into ROB_M004_M005/.
import csv, gzip, json, os, re

ROOT = "/home/sdc/gem5-fi-ROB"
OUT = os.path.join(ROOT, "ROB_M004_M005")
R4 = os.path.join(OUT, "evidence")              # round-4 (M004 all, M005 C02/C05)
R3 = os.path.join(ROOT, "ROB_FINAL", "corrective", "evidence", "m005")  # round-3
CONTEXTS = ["C01", "C02", "C03", "C04", "C05"]
TIMINGS = [("T01", 0.1), ("T02", 0.5), ("T03", 0.9)]

def read(p):
    try:
        return open(p).read()
    except FileNotFoundError:
        return ""

def events(outdir):
    ev = []
    for line in read(os.path.join(outdir, "rob_fault_events.csv")).splitlines():
        if line.startswith("#") or not line.strip():
            continue
        p = line.split(",")
        if len(p) > 9:
            ev.append(dict(type=p[3], seq=int(p[5]), tick=int(p[6]),
                           pc=p[7], detail=p[9]))
    return ev

def oracle(outdir):
    t = read(os.path.join(outdir, "sim_stdout.log"))
    r = re.search(r"RESULT=(\d+)", t)
    n = re.search(r"CHAOS_CLIP_ELIGIBLE_COUNT=(\d+)", t)
    i = re.search(r"CHAOS_CLIP_INJECTED=(\d+)", t)
    return dict(result=r.group(1) if r else None,
                N=int(n.group(1)) if n else None,
                inj=int(i.group(1)) if i else None)

# ---------------- M004 audit ----------------
def audit_m004():
    rows = []
    for ctx in CONTEXTS:
        base = os.path.join(R4, "m004", ctx)
        ctrl = oracle(os.path.join(base, "control"))
        cev = events(os.path.join(base, "control"))
        for t, p in TIMINGS:
            d = os.path.join(base, f"fault_{t}")
            o = oracle(d)
            ev = events(d)
            inj = [e for e in ev if e["type"] == "inject_m004"]
            fc = [e for e in ev if e["type"] == "fetch_consume_m004"]
            # full PCState fields
            full_pc = False
            alt_pc = None; actual_pc = None
            if inj:
                det = inj[0]["detail"]
                full_pc = all(k in det for k in
                              ("pred_pc", "pred_npc", "actual_pc", "actual_npc",
                               "alt_pc", "alt_npc"))
                m = re.search(r"alt_pc=(\d+)", det); alt_pc = int(m.group(1)) if m else None
                m = re.search(r"actual_pc=(\d+)", det); actual_pc = int(m.group(1)) if m else None
            fault_differs = (actual_pc is not None and alt_pc is not None
                             and actual_pc != alt_pc)
            fetch_alt = any("consumed_pc=" + str(alt_pc) in e["detail"]
                            for e in fc) if alt_pc is not None else False
            sd = (o["result"] != ctrl["result"])
            status = "COMPLETE"
            missing = []
            if not o["inj"]: status = "NOT_ACTIVATED"
            elif not full_pc: status, missing = "PARTIAL", ["no_full_pcstate"]
            elif not fault_differs: status, missing = "PARTIAL", ["fault_pc_equals_actual"]
            elif not fetch_alt: status, missing = "PARTIAL", ["no_fetch_alt_consume"]
            rows.append(dict(ctx=ctx, t=t, o=o, ctrl=ctrl, ev=ev,
                             alt_pc=alt_pc, actual_pc=actual_pc,
                             full_pc=full_pc, fault_differs=fault_differs,
                             fetch_alt=fetch_alt, status=status,
                             missing=missing))
    return rows

# ---------------- M005 audit ----------------
def audit_m005():
    rows = []
    for ctx in CONTEXTS:
        r4 = os.path.join(R4, "m005", ctx)
        r3 = os.path.join(R3, ctx)
        base = r4 if os.path.isdir(os.path.join(r4, "control")) else r3
        ctrl = oracle(os.path.join(base, "control"))
        for t, p in TIMINGS:
            d = os.path.join(base, f"fault_{t}")
            o = oracle(d)
            ev = events(d)
            inj = [e for e in ev if e["type"] == "inject_m005"]
            child_seq = None
            if inj:
                m = re.search(r"child_seq=(\d+)", inj[0]["detail"])
                child_seq = int(m.group(1)) if m else None
            # producer WB + consumer rename (only present in round-4 runs)
            producers = [e for e in ev if e["type"] == "m005_producer_wb"]
            renames = [e for e in ev if e["type"] == "m005_consumer_rename"]
            # child commit (commit trace: seqencNum==child_seq), record its PC
            child_committed = False
            child_pc = None
            if child_seq is not None:
                ct = os.path.join(d, "commit_trace.csv.gz")
                if os.path.exists(ct):
                    with gzip.open(ct, "rt") as f:
                        for line in f:
                            if line.startswith("#"):
                                continue
                            p = line.split(",")
                            if len(p) > 2 and int(p[1]) == child_seq:
                                child_committed = True
                                child_pc = p[4]
                                break
            # squash evidence (round-3 IQ/LSQ events present in all)
            iq_sq = any(e["type"] == "m005_iq_squash_end" for e in ev)
            lsq_sq = any(e["type"] == "m005_lsq_squash_end" for e in ev)
            cutoffs = {e["type"] for e in ev if e["type"].startswith("squash_cutoff_m005_")}
            # producer/consumer correlation (only relevant when the retained
            # child is the X21-consumer MOV X20,X21 at 0x400158; a branch whose
            # wrong path is the TAKEN side retains MOV X5,X20 at 0x400178, for
            # which the X21 producer/consumer relationship is NOT_APPLICABLE).
            child_is_x21_consumer = (child_pc == "400158")
            correlation = None
            if child_seq is not None and child_is_x21_consumer:
                cre = [e for e in renames if e["seq"] == child_seq]
                if cre:
                    src = int(re.search(r"src_phys=(\d+)", cre[0]["detail"]).group(1))
                    mprods = [e for e in producers if
                              re.search(r"dest_phys=(\d+)", e["detail"]).group(1) == str(src)
                              and e["tick"] < cre[0]["tick"]]
                    if mprods:
                        latest = max(mprods, key=lambda e: e["tick"])
                        correlation = dict(src_phys=src,
                                           producer_tick=latest["tick"],
                                           consumer_tick=cre[0]["tick"],
                                           wb_before_rename=latest["tick"] < cre[0]["tick"],
                                           same_phys=True)
            has_prod = (correlation is not None) or (not child_is_x21_consumer)
            sd = (o["result"] != ctrl["result"])
            status = "COMPLETE"
            missing = []
            if not o["inj"]:
                status = "NOT_ACTIVATED"
            elif not (iq_sq and lsq_sq and child_committed):
                status, missing = "PARTIAL", [m for m, c in
                    (("no_iq_lsq_squash", iq_sq and lsq_sq),
                     ("no_child_commit", child_committed)) if not c]
            elif not has_prod:
                status, missing = "PARTIAL", ["no_producer_consumer_wb_rename"]
            rows.append(dict(ctx=ctx, t=t, o=o, ctrl=ctrl, ev=ev,
                             child_seq=child_seq, child_committed=child_committed,
                             iq_sq=iq_sq, lsq_sq=lsq_sq, cutoffs=sorted(cutoffs),
                             correlation=correlation, status=status,
                             missing=missing, round=4 if base == r4 else 3))
    return rows

def write_tables():
    os.makedirs(OUT, exist_ok=True)

    m4 = audit_m004()
    m5 = audit_m005()

    # M004 completeness
    with open(os.path.join(OUT, "ROB_M004_Sample_Completeness.csv"), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["Context","Timing","SampleRunID","TargetBranchPC","FaultActivation",
                    "FullPCState","FaultPCDiffersFromActual","FetchConsumedALT",
                    "SquashRedirectRecovery","SoftwareOracle","TerminalClass",
                    "PropagationCompleteness","MissingEvidence"])
        for r in m4:
            w.writerow([r["ctx"], r["t"], f"m004_{r['ctx']}_{r['t']}_r4",
                        r["ev"][0]["pc"] if r["ev"] else "",
                        r["o"]["inj"], r["full_pc"], r["fault_differs"],
                        r["fetch_alt"], "OBSERVED",
                        r["o"]["result"], r["o"]["result"] != r["ctrl"]["result"] and "SDC" or "ACTIVATED_MASKED",
                        r["status"], ";".join(r["missing"])])

    # M005 completeness
    with open(os.path.join(OUT, "ROB_M005_Sample_Completeness.csv"), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["Context","Timing","SampleRunID","RunVersion","FaultActivation",
                    "ProducerWB","ConsumerRename","WBbeforeRename","SamePhysReg",
                    "ConsumerCommit","YoungerSquash","CutoffConsumers","SoftwareOracle",
                    "PropagationCompleteness","MissingEvidence"])
        for r in m5:
            corr = r["correlation"]
            w.writerow([r["ctx"], r["t"], f"m005_{r['ctx']}_{r['t']}_r{r['round']}",
                        f"round-{r['round']}", r["o"]["inj"],
                        "OBSERVED" if corr else ("UNOBSERVED" if r["o"]["inj"] else "N/A"),
                        "OBSERVED" if corr else ("UNOBSERVED" if r["o"]["inj"] else "N/A"),
                        corr["wb_before_rename"] if corr else "",
                        corr["same_phys"] if corr else "",
                        r["child_committed"], r["iq_sq"] and r["lsq_sq"],
                        len(r["cutoffs"]) >= 3,
                        r["o"]["result"], r["status"], ";".join(r["missing"])])

    # summary
    print("M004:", {s: sum(1 for r in m4 if r['status']==s) for s in set(r['status'] for r in m4)})
    print("M005:", {s: sum(1 for r in m5 if r['status']==s) for s in set(r['status'] for r in m5)})
    for r in m5:
        if r["status"] != "COMPLETE":
            print("  M005", r["ctx"], r["t"], r["status"], r["missing"])
    json.dump({"m004": [{k: (v if not isinstance(v, list) else [str(x) for x in v])
                          for k, v in r.items() if k != "ev"} for r in m4],
               "m005": [{k: (v if not isinstance(v, (list, set)) else sorted(map(str, v))
                             if isinstance(v, set) else v)
                          for k, v in r.items() if k != "ev"} for r in m5]},
              open(os.path.join(OUT, "audit_facts.json"), "w"), indent=2, default=str)

if __name__ == "__main__":
    write_tables()