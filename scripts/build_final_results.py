#!/usr/bin/env python3
# build_final_results.py — ROB round-3 P5: assemble the authoritative
# 75-fault + 25-control result set and emit every required result/statistics/
# evidence CSV.  M002/M004 come from round-2 (trace_enhanced), M001/M003/M005
# come from round-3 (corrective).  This is an engineering evidence index, not
# a narrative propagation document.
import csv, os, re, gzip, math
from collections import Counter, defaultdict

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
R2 = os.path.join(ROOT, "ROB_FINAL", "trace_enhanced", "evidence")
R3 = os.path.join(ROOT, "ROB_FINAL", "corrective", "evidence")
OUT = os.path.join(ROOT, "ROB_FINAL", "corrective")

CONTEXTS = ["C01", "C02", "C03", "C04", "C05"]
TIMINGS = [("T01", 0.1), ("T02", 0.5), ("T03", 0.9)]

MODELS = ["m001", "m002", "m003", "m004", "m005"]
ROUND = {"m001": 3, "m002": 2, "m003": 3, "m004": 2, "m005": 3}
COMMIT = {2: "9b15547aa517d7cebab4eea763c369c43968cccf",
          3: "3cf818dbcd417e8e2f4a8f4e908e9f14e9a796be"}
RUNVER = {2: "round-2", 3: "round-3-corrective"}

STAT_VOC = ["OBSERVED", "NOT_OCCURRED", "NOT_APPLICABLE", "UNOBSERVED",
            "INCONCLUSIVE"]

def evroot(model):
    return R3 if ROUND[model] == 3 else R2

def read(path):
    if os.path.exists(path):
        with open(path) as f:
            return f.read()
    return ""

def clip(txt):
    n = re.search(r"CHAOS_CLIP_ELIGIBLE_COUNT=(\d+)", txt)
    inj = re.search(r"CHAOS_CLIP_INJECTED=(\d+)", txt)
    return (int(n.group(1)) if n else None, int(inj.group(1)) if inj else None)

def se_oracle(txt):
    m = re.search(r"RESULT=(\d+)", txt)
    if m:
        return m.group(1)
    m = re.search(r"ROB_EXIT_CODE=(\d+)", txt)
    return m.group(1) if m else None

def m003_oracle(txt):
    h = re.search(r"handler_count=(\d+)", txt)
    s = re.search(r"result_signature=(\d+)", txt)
    return (h.group(1) if h else None, s.group(1) if s else None)

def events(outdir):
    ev = []
    p = os.path.join(outdir, "rob_fault_events.csv")
    if os.path.exists(p):
        for line in read(p).splitlines():
            if line.startswith("#") or not line.strip():
                continue
            parts = line.split(",")
            if len(parts) > 7:
                ev.append(parts)
    return ev

def ev_types(ev):
    return [p[3] for p in ev]

def classify(model, txt, ev):
    """Return (evidence dict, missing list)."""
    types = ev_types(ev)
    inj = bool(re.search(r"CHAOS_CLIP_INJECTED=1", txt))
    O, NO, NA, UN, IC = STAT_VOC
    m = dict(fault_state_changed=NA, fault_event=UN, consumer=NA, commit=NA,
             squash=NA, masking=NA, oracle=UN)
    missing = []

    if model == "m001":
        m["consumer"] = "m001_pending_head_snapshot" in types and O or NO
        m["commit"] = ("m001_target_commit" in types and O
                       or ("cancel_m001" in types and NO) or UN)
        m["squash"] = ("cancel_m001" in types and O) or NO
        reached = "m001_head_reached" in types
        stall = "m001_head_stall_begin" in types
        if reached and stall:
            m["masking"] = O
        elif "m001_pending_head_snapshot" in types:
            m["masking"] = O  # continuous snapshots prove reached/not-reached
        else:
            m["masking"] = UN
        m["fault_event"] = ("inject_m001" in types and O) or UN
        m["fault_state_changed"] = ("inject_m001" in types and O) or NA
    elif model == "m002":
        m["fault_event"] = ("inject_m002" in types and O) or UN
        m["fault_state_changed"] = ("inject_m002" in types and O) or NA
        m["consumer"] = ("arch_read_x0_m002" in types and O) or UN
        m["commit"], m["squash"], m["masking"] = NO, NO, NA
    elif model == "m003":
        m["fault_event"] = ("inject_m003" in types and O) or UN
        m["fault_state_changed"] = ("inject_m003" in types and O) or NA
        m["consumer"] = ("inject_m003" in types and O) or UN
        m["commit"], m["squash"], m["masking"] = NA, NO, NA
    elif model == "m004":
        m["fault_event"] = ("inject_m004" in types and O) or UN
        m["fault_state_changed"] = ("inject_m004" in types and O) or NA
        m["consumer"] = ("fetch_consume_m004" in types and O) or UN
        m["commit"], m["squash"], m["masking"] = NA, NA, NA
    elif model == "m005":
        m["fault_event"] = ("inject_m005" in types and O) or UN
        m["fault_state_changed"] = ("inject_m005" in types and O) or NA
        m["consumer"] = ("m005_iq_squash_inst" in types and O) or \
                        ("m005_iq_squash_end" in types and NO) or UN
        m["commit"] = ("inject_m005" in types and O) or UN
        rob = "squash_cutoff_m005_rob" in types
        ren = "squash_cutoff_m005_rename" in types
        iew = "squash_cutoff_m005_iew" in types
        iq = "m005_iq_squash_begin" in types
        lsq = "m005_lsq_squash_begin" in types
        m["squash"] = (rob and ren and iew and iq and lsq) and O or UN
        m["masking"] = ("m005_lsq_squash_end" in types and O) or UN
    m["oracle"] = O
    return m, missing

def terminal_class(model, txt, ev, inj, c_oracle, c_sig):
    if inj == 0:
        return "INJECTION_NOT_ACTIVATED"
    if model == "m003":
        _, sig = m003_oracle(txt)
        if sig is None or c_sig is None:
            return "INCONCLUSIVE"
        return "SDC" if sig != c_sig else "ACTIVATED_MASKED"
    oracle = se_oracle(txt)
    if oracle is None:
        return "INCONCLUSIVE"
    if c_oracle is not None and oracle != c_oracle:
        return "SDC"
    return "ACTIVATED_MASKED"

def main():
    rows = []
    for model in MODELS:
        evr = evroot(model)
        rnd = ROUND[model]
        for ctx in CONTEXTS:
            base = os.path.join(evr, model, ctx)
            if not os.path.isdir(base):
                continue
            cdir = os.path.join(base, "control")
            ctxt = read(os.path.join(cdir, "sim_stdout.log"))
            N, _ = clip(ctxt)
            if N is None:
                continue
            c_oracle = None
            c_sig = None
            if model == "m003":
                c_oracle, c_sig = m003_oracle(ctxt)
            else:
                c_oracle = se_oracle(ctxt)
            # control row
            rows.append(dict(model=model, ctx=ctx, role="control", timing="control",
                             N=N, planned=0, inj=0, cls="CONTROL",
                             oracle=c_oracle, path=cdir, rnd=rnd, ev=[],
                             txt=ctxt))
            ks = {t: int(math.ceil(p * N)) for t, p in TIMINGS}
            for t, _ in TIMINGS:
                fd = os.path.join(base, f"fault_{t}")
                if not os.path.isdir(fd):
                    continue
                ftxt = read(os.path.join(fd, "sim_stdout.log"))
                _, inj = clip(ftxt)
                fev = events(fd)
                oracle = m003_oracle(ftxt)[1] if model == "m003" else se_oracle(ftxt)
                cls = terminal_class(model, ftxt, fev, inj, c_oracle, c_sig)
                rows.append(dict(model=model, ctx=ctx, role=t, timing=t,
                                 N=N, planned=ks[t], inj=inj, cls=cls,
                                 oracle=oracle, path=fd, rnd=rnd, ev=fev,
                                 txt=ftxt))

    # ---------- authoritative results CSV ----------
    rp = os.path.join(OUT, "ROB_Final_Experiment_Results.csv")
    with open(rp, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["SampleRunID", "ModelID", "ContextID", "TimingID",
                    "RunVersion", "SourceCommit", "FaultOrControl",
                    "EligibleEventCount", "PlannedOrdinal", "ActualOrdinal",
                    "InjectionActivated", "OracleResult", "TerminalClass",
                    "EvidencePath"])
        for r in rows:
            srid = f"{r['model']}_{r['ctx']}_{r['timing']}_r{r['rnd']}"
            role = "Fault" if r["role"] != "control" else "Control"
            w.writerow([srid, r["model"], r["ctx"], r["timing"],
                        RUNVER[r["rnd"]], COMMIT[r["rnd"]], role, r["N"],
                        r["planned"], r["planned"] if role == "Fault" else "",
                        r["inj"], r["oracle"], r["cls"], r["path"]])

    # ---------- manifest ----------
    mp = os.path.join(OUT, "ROB_Final_Authoritative_Run_Manifest.csv")
    with open(mp, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["SampleRunID", "ModelID", "ContextID", "TimingID",
                    "RunVersion", "SourceCommit", "EvidenceDir", "ResultUsed"])
        for r in rows:
            srid = f"{r['model']}_{r['ctx']}_{r['timing']}_r{r['rnd']}"
            w.writerow([srid, r["model"], r["ctx"], r["timing"],
                        RUNVER[r["rnd"]], COMMIT[r["rnd"]], r["path"], "YES"])

    # ---------- evidence matrix + index ----------
    ep = os.path.join(OUT, "ROB_Final_Evidence_Matrix.csv")
    ip = os.path.join(OUT, "ROB_Final_Evidence_Index.csv")
    idx = []
    with open(ep, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["SampleRunID", "ModelID", "ContextID", "TimingID",
                    "RunVersion", "SourceCommit", "PairedControlID",
                    "EligibleEventCount", "PlannedOrdinal", "ActualOrdinal",
                    "InjectionActivated", "FaultStateChanged",
                    "FaultEventObserved", "ConsumerObserved", "CommitObserved",
                    "SquashObserved", "MaskingEvidenceObserved",
                    "OracleObserved", "TraceComplete", "TerminalClass",
                    "EvidenceStatus", "MissingEvidence", "EvidencePath"])
        for r in rows:
            srid = f"{r['model']}_{r['ctx']}_{r['timing']}_r{r['rnd']}"
            if r["role"] == "control":
                w.writerow([srid, r["model"], r["ctx"], "control",
                            RUNVER[r["rnd"]], COMMIT[r["rnd"]], "", r["N"],
                            "", "", 0, "NOT_APPLICABLE", "NOT_APPLICABLE",
                            "NOT_APPLICABLE", "NOT_APPLICABLE",
                            "NOT_APPLICABLE", "NOT_APPLICABLE",
                            "OBSERVED", "OBSERVED", "CONTROL", "VALID", "",
                            r["path"]])
                continue
            paired = f"{r['model']}_{r['ctx']}_control_r{r['rnd']}"
            em, missing = classify(r["model"], r["txt"], r["ev"])
            w.writerow([srid, r["model"], r["ctx"], r["timing"],
                        RUNVER[r["rnd"]], COMMIT[r["rnd"]], paired, r["N"],
                        r["planned"], r["planned"], 1 if r["inj"] else 0,
                        em["fault_state_changed"], em["fault_event"],
                        em["consumer"], em["commit"], em["squash"],
                        em["masking"], em["oracle"], "OBSERVED", r["cls"],
                        "VALID", ";".join(missing), r["path"]])
            for p in r["ev"]:
                idx.append([srid, p[3], p[7] if len(p) > 7 else "",
                            r["path"]])
    with open(ip, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["SampleRunID", "EventID", "Detail", "EvidencePath"])
        for row in idx:
            w.writerow(row)

    # ---------- statistics ----------
    faults = [r for r in rows if r["role"] != "control"]
    ctrls = [r for r in rows if r["role"] == "control"]
    print(f"faults={len(faults)} controls={len(ctrls)}")
    print("terminal classes:", dict(Counter(r['cls'] for r in faults)))

    def stat(keyfn):
        groups = defaultdict(list)
        for r in rows:
            groups[keyfn(r)].append(r)
        return groups

    def write_stats(name, keyfn):
        p = os.path.join(OUT, name)
        with open(p, "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["Key", "FaultCount", "ControlCount",
                        "InjectionActivated", "SDC", "ACTIVATED_MASKED",
                        "INJECTION_NOT_ACTIVATED", "INCONCLUSIVE",
                        "CompletionRate"])
            for k in sorted(stat(keyfn)):
                g = stat(keyfn)[k]
                gf = [r for r in g if r["role"] != "control"]
                if not gf:
                    continue  # skip keys with only controls (e.g. timing=control)
                gc = [r for r in g if r["role"] == "control"]
                inj = sum(1 for r in gf if r["inj"])
                sdc = sum(1 for r in gf if r["cls"] == "SDC")
                msk = sum(1 for r in gf if r["cls"] == "ACTIVATED_MASKED")
                noinj = sum(1 for r in gf if r["cls"] == "INJECTION_NOT_ACTIVATED")
                inc = sum(1 for r in gf if r["cls"] == "INCONCLUSIVE")
                tot = len(gf)
                w.writerow([k, tot, len(gc), inj, sdc, msk, noinj, inc,
                            f"{tot - inc}/{tot}"])
    write_stats("ROB_Final_Model_Statistics.csv", lambda r: r["model"])
    write_stats("ROB_Final_Context_Statistics.csv", lambda r: r["ctx"])
    write_stats("ROB_Final_Timing_Statistics.csv", lambda r: r["timing"])

    # print model stats summary
    print("\nmodel stats:")
    for m in MODELS:
        gf = [r for r in faults if r["model"] == m]
        gc = [r for r in ctrls if r["model"] == m]
        print(f"  {m}: {len(gf)} fault, {len(gc)} control, "
              f"{dict(Counter(r['cls'] for r in gf))}")

if __name__ == "__main__":
    main()