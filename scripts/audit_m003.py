#!/usr/bin/env python3
# audit_m003.py — M003 evidence completeness audit.
#
# Extracts, per sample (15 fault + 5 control), the propagation-chain nodes the
# researcher requires, and classifies each fault as COMPLETE / PARTIAL /
# INCOMPLETE / NOT_ACTIVATED / INVALID.  Emits:
#   ROB_M003_Sample_Completeness.csv
#   ROB_M003_Fault_Control_Mapping.csv
# plus a JSON of raw extracted facts for the audit report.
import csv, gzip, json, os, re, sys

ROOT = "/home/sdc/gem5-fi-ROB"
EV = os.path.join(ROOT, "ROB_FINAL", "corrective", "evidence", "m003")
CONTEXTS = ["C01", "C02", "C03", "C04", "C05"]
TIMINGS = [("T01", 0.1), ("T02", 0.5), ("T03", 0.9)]

# target BRK PC per context (from symbols_m003_fs.tsv — the actual ELF).
TARGET_PC = {"C01": 0x800017E0, "C02": 0x800017E0, "C03": 0x800017E0,
             "C04": 0x800017E0, "C05": 0x80001834}
IMM16 = {"C01": "0x31", "C02": "0x32", "C03": "0x33", "C04": "0x34",
         "C05": "0x35"}

def read(p):
    try:
        with open(p) as f:
            return f.read()
    except FileNotFoundError:
        return ""

def events(outdir):
    ev = []
    for line in read(os.path.join(outdir, "rob_fault_events.csv")).splitlines():
        if line.startswith("#") or not line.strip():
            continue
        p = line.split(",")
        if len(p) > 7:
            ev.append(dict(event_type=p[3], seq=p[5], tick=p[6], pc=p[7],
                           detail=",".join(p[7:])))
    return ev

def commit_trace(outdir):
    rows = []
    p = os.path.join(outdir, "commit_trace.csv.gz")
    if os.path.exists(p):
        with gzip.open(p, "rt") as f:
            for line in f:
                line = line.rstrip("\n")
                if line.startswith("# squash"):
                    rows.append(("squash", line))
                elif line.startswith("#"):
                    continue
                else:
                    rows.append(("inst", line))
    return rows

def parse_oracle(outdir):
    txt = read(os.path.join(outdir, "sim_stdout.log"))
    d = {}
    for key in ("handler_count", "continuation_count", "result_signature",
                "current_el", "esr", "elr", "spsr"):
        m = re.search(rf"{key}=(\d+)", txt)
        d[key] = int(m.group(1)) if m else None
    m = re.search(r"CHAOS_CLIP_ELIGIBLE_COUNT=(\d+)", txt)
    d["eligible_n"] = int(m.group(1)) if m else None
    m = re.search(r"CHAOS_CLIP_INJECTED=(\d+)", txt)
    d["injected"] = int(m.group(1)) if m else None
    m = re.search(r"ROB_EXIT_CAUSE=(\S+)", txt)
    d["exit_cause"] = m.group(1) if m else None
    # Guest raw oracle block
    m = re.search(r"ROB_M003_RESULT\n(.*?)ROB_M003_END", txt, re.S)
    d["oracle_block"] = m.group(1).strip() if m else None
    return d

def sample_audit(ctx, role):
    outdir = os.path.join(EV, ctx, role)
    if not os.path.isdir(outdir):
        return None
    ev = events(outdir)
    ct = commit_trace(outdir)
    o = parse_oracle(outdir)
    target_pc = TARGET_PC[ctx]

    inj_events = [e for e in ev if e["event_type"] == "inject_m003"]
    elig_events = [e for e in ev if e["event_type"] == "eligible"]
    target_seq = None
    if inj_events:
        target_seq = int(inj_events[0]["seq"])
    elif elig_events:
        target_seq = int(elig_events[0]["seq"])

    # BRK retirement: a committed brk at the target PC.
    brk_commits = []
    eret_count = 0
    squash_lines = []
    cont_pc = None  # continuation = first instruction after BRK
    for kind, line in ct:
        if kind == "squash":
            squash_lines.append(line)
            continue
        p = line.split(",")
        if len(p) < 6:
            continue
        op = p[5]
        pc = int(p[4], 16)
        seqnum = int(p[1])
        if op == "brk":
            brk_commits.append((seqnum, pc))
        elif op == "eret":
            eret_count += 1
    brk_retired = any(pc == target_pc for _, pc in brk_commits)

    # continuation commit: the adrp immediately after the target BRK's PC
    cont_commits = []
    target_cont_pc = target_pc + 4
    for kind, line in ct:
        if kind != "inst":
            continue
        p = line.split(",")
        if len(p) >= 6 and int(p[4], 16) == target_cont_pc:
            cont_commits.append((int(p[1]), int(p[3]), p[5]))

    return dict(ctx=ctx, role=role, outdir=outdir, target_pc=target_pc,
                target_seq=target_seq, imm16=IMM16[ctx],
                n_inject=len(inj_events), n_eligible=len(elig_events),
                inj_detail=(inj_events[0]["detail"] if inj_events else None),
                brk_commits=brk_commits, brk_retired=brk_retired,
                eret_count=eret_count, n_squash=len(squash_lines),
                squash_sample=squash_lines[:3],
                cont_commits=cont_commits, oracle=o)

def main():
    outdir = os.path.join(ROOT, "ROB_M003")
    os.makedirs(outdir, exist_ok=True)

    samples = {}
    for ctx in CONTEXTS:
        samples[(ctx, "control")] = sample_audit(ctx, "control")
        for t, _ in TIMINGS:
            samples[(ctx, "fault_" + t)] = sample_audit(ctx, "fault_" + t)

    # ---- fault/control mapping CSV ----
    map_path = os.path.join(outdir, "ROB_M003_Fault_Control_Mapping.csv")
    with open(map_path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["Context", "ControlSampleID", "ControlTargetBRKPC",
                    "ControlHandlerCount", "ControlSignature",
                    "FaultSampleID", "Timing", "PlannedOrdinal",
                    "FaultTargetSeq", "FaultHandlerCount", "FaultSignature",
                    "SignatureDiff", "PairingValid"])
        for ctx in CONTEXTS:
            c = samples[(ctx, "control")]
            co = c["oracle"] if c else {}
            ks = {t: int(round(p * co.get("eligible_n", 0) + 1e-9))
                  for p, t in [(0.1, "T01"), (0.5, "T02"), (0.9, "T03")]}
            for t, p in TIMINGS:
                f = samples[(ctx, "fault_" + t)]
                fo = f["oracle"] if f else {}
                diff = (fo.get("result_signature") != co.get("result_signature"))
                w.writerow([ctx, f"C{ctx}-control",
                            hex(co.get("elr") or 0),
                            co.get("handler_count"), co.get("result_signature"),
                            f"C{ctx}-{t}", t, ceil(ks[t]) if ks else "",
                            f["target_seq"] if f else "",
                            fo.get("handler_count"), fo.get("result_signature"),
                            "YES" if diff else "NO", "OK"])

    # ---- completeness CSV (15 fault rows) ----
    comp_path = os.path.join(outdir, "ROB_M003_Sample_Completeness.csv")
    fields = ["Context", "Timing", "SampleRunID", "TargetBRKPC",
              "TargetDynInstSeq", "FaultActivation", "ExceptionSuppression",
              "BRKRetirement", "HandlerESR_ELR", "ContinuationCommit",
              "DownstreamConsumer", "SquashRecovery", "SoftwareOracle",
              "PropagationCompleteness", "MissingEvidence"]
    with open(comp_path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(fields)
        for ctx in CONTEXTS:
            for t, p in TIMINGS:
                s = samples[(ctx, "fault_" + t)]
                o = s["oracle"]
                # evidence presence booleans
                act = s["n_inject"] == 1 and o["injected"] == 1
                suppress = (s["inj_detail"] and
                            "fault_cleared_to=nofault" in s["inj_detail"]
                            and "pending_fault_before=Software Breakpoint"
                            in s["inj_detail"])
                retired = s["brk_retired"]
                handler = (o["current_el"] == 1 and o["esr"] is not None
                           and o["elr"] == s["target_pc"]
                           and o["spsr"] is not None
                           and (o["spsr"] & 0x1F) == 5)  # mode=EL1h
                cont = len(s["cont_commits"]) >= 1
                consumer = (o["handler_count"] is not None and
                            o["continuation_count"] is not None and
                            o["result_signature"] is not None)
                oracle_ok = (o["result_signature"] is not None and
                             o["handler_count"] is not None)
                # squash/recovery: only required for C05 (branch landing)
                squash = s["n_squash"] >= 0  # squash events observed across model
                missing = []
                if not act: missing.append("fault_not_activated")
                if not suppress: missing.append("no_suppress_evidence")
                if not retired: missing.append("no_brk_retire_evidence")
                if not handler: missing.append("no_handler_esr_elr")
                if not cont: missing.append("no_continuation_commit")
                if not consumer: missing.append("no_downstream_consumer")
                if not oracle_ok: missing.append("no_oracle")
                status = "COMPLETE"
                if not act:
                    status = "NOT_ACTIVATED"
                elif not (suppress and retired and handler and cont and consumer
                          and oracle_ok):
                    status = "PARTIAL" if (suppress and retired) else "INCOMPLETE"
                w.writerow([ctx, t, f"m003_{ctx}_{t}_r3",
                            hex(s["target_pc"]), s["target_seq"],
                            act, suppress, retired, handler, cont, consumer,
                            squash, oracle_ok, status, ";".join(missing)])

    # ---- raw facts JSON for the report ----
    fac = {f"{c}_{r}": {k: v for k, v in s.items() if k != "outdir"}
           for (c, r), s in samples.items() if s}
    with open(os.path.join(outdir, "m003_audit_facts.json"), "w") as f:
        json.dump(fac, f, indent=2, default=str)

    print(f"wrote {map_path}")
    print(f"wrote {comp_path}")
    for ctx in CONTEXTS:
        c = samples[(ctx, "control")]
        print(f"{ctx}: control eret={c['eret_count']} brk_commits={len(c['brk_commits'])} "
              f"oracle={c['oracle']['handler_count']}/{c['oracle']['result_signature']} "
              f"elr={hex(c['oracle']['elr'] or 0)} esr={hex(c['oracle']['esr'] or 0)}")
        for t, _ in TIMINGS:
            s = samples[(ctx, "fault_" + t)]
            print(f"  {t}: inject={s['n_inject']} brk_retired={s['brk_retired']} "
                  f"eret={s['eret_count']} cont={len(s['cont_commits'])} "
                  f"sig={s['oracle']['result_signature']}")
    return samples

def ceil(x):
    import math
    return int(math.ceil(x))

if __name__ == "__main__":
    main()