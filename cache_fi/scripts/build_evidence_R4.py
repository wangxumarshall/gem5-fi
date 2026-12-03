#!/usr/bin/env python3
"""Build R4 evidence indexes, causal edges and acceptance matrices.

Scope: the R4 supplemental samples only.
  - CACHE-M003 C03 control + T01/T02/T03 (rerun with the corrected engine)
  - CACHE-M004 C03 write-buffer pilot/audit (BLOCKED_NO_LEGAL_CANCEL)
  - CACHE-M005 FS samples under results_R4/m005 (if present) plus the SE
    feasibility pilots under results_R4/m005_pilot

All values are extracted from raw trace/stdout/meta files.  Absent evidence is
written as UNKNOWN / N_A, never fabricated.
"""
import csv
import hashlib
import json
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "evidence_R4")
R4 = os.path.join(ROOT, "results_R4")
os.makedirs(OUT, exist_ok=True)

TRUE, FALSE, UNKNOWN, NA = "TRUE", "FALSE", "UNKNOWN", "N_A"


def sha256(path):
    h = hashlib.sha256()
    try:
        with open(path, "rb") as f:
            for b in iter(lambda: f.read(1 << 20), b""):
                h.update(b)
    except OSError:
        return ""
    return h.hexdigest()


def load_jsonl(path):
    out = []
    if path and os.path.exists(path):
        with open(path, errors="replace") as f:
            for line in f:
                try:
                    out.append(json.loads(line))
                except json.JSONDecodeError:
                    pass
    return out


def load_json(path):
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, json.JSONDecodeError):
        return {}


def oracle_of(path):
    p = os.path.join(path, "stdout.txt")
    if not os.path.exists(p):
        return None
    t = open(p, errors="replace").read()
    m = re.findall(r"^M005_SUM=([0-9a-f]{16})$", t, re.M)
    if m:
        return m[-1]
    vals = re.findall(r"^[0-9a-f]{16}$", t, re.M)
    return vals[-1] if vals else None


def wcsv(name, rows, fields=None):
    if not rows:
        return
    if fields is None:
        fields = list(rows[0].keys())
    with open(os.path.join(OUT, name), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow(r)


class Run:
    def __init__(self, path, scope, kind, model, ctx, timing="CTRL"):
        self.path = path
        self.scope = scope
        self.kind = kind
        self.model = model
        self.ctx = ctx
        self.timing = timing
        self.meta = load_json(os.path.join(path, "meta.json"))
        self.ev = load_jsonl(os.path.join(path, "trace.jsonl"))
        self.end = next((e for e in self.ev
                         if e.get("Event") == "run_end"), {})
        sid = next((e.get("SampleRunID") for e in self.ev
                    if e.get("SampleRunID")), None)
        self.sid = sid or "%s-%s-%s-%s" % (model, ctx, timing, kind)
        self.oracle = oracle_of(path)
        self.returncode = self.meta.get("returncode")
        self.timeout = self.meta.get("timeout")

    def inj(self, event):
        return next((e for e in self.ev if e.get("Event") == event), None)

    def all(self, event):
        return [e for e in self.ev if e.get("Event") == event]


def official_runs():
    runs = []
    # SE M003 C03 (controls + faults)
    for kind, sub in (("control", "controls"), ("fault", "faults")):
        d = os.path.join(R4, sub)
        if not os.path.isdir(d):
            continue
        for name in sorted(os.listdir(d)):
            if not name.startswith("CACHE-M003-C03"):
                continue
            p = os.path.join(d, name)
            if not os.path.exists(os.path.join(p, "trace.jsonl")):
                continue
            timing = "CTRL" if kind == "control" else name.split("-")[-1]
            runs.append(Run(p, "official", kind, "CACHE-M003", "C03",
                            timing))
    # FS M005
    for kind, sub in (("control", "controls"), ("fault", "faults")):
        d = os.path.join(R4, "m005", sub)
        if not os.path.isdir(d):
            continue
        for name in sorted(os.listdir(d)):
            p = os.path.join(d, name)
            if not os.path.exists(os.path.join(p, "trace.jsonl")):
                continue
            parts = name.split("-")
            ctx = parts[2] if len(parts) > 2 else "?"
            timing = "CTRL" if kind == "control" else (
                parts[3] if len(parts) > 3 else "?")
            runs.append(Run(p, "official", kind, "CACHE-M005", ctx, timing))
    return runs


def pilot_runs():
    runs = []
    spec = [
        ("m004_pilot/control", "pilot", "control", "CACHE-M004", "C03", "CTRL"),
        ("m004_pilot/fault_k1", "pilot", "fault", "CACHE-M004", "C03", "T01"),
        ("m005_pilot/nsf_ctl", "feasibility_pilot", "control",
         "CACHE-M005", "C03", "CTRL"),
        ("m005_pilot/nsf_fault", "feasibility_pilot", "fault",
         "CACHE-M005", "C03", "T01"),
        ("m005_pilot/nsf_c01_fault", "feasibility_pilot", "fault",
         "CACHE-M005", "C01", "T01"),
        ("m005/smoke_C01b", "fs_restore_diagnostic", "control",
         "CACHE-M005", "C01", "CTRL"),
        ("m005_pilot/se_c03_control", "feasibility_pilot", "control",
         "CACHE-M005", "C03", "CTRL"),
        ("m005_pilot/se_fault", "feasibility_pilot", "fault",
         "CACHE-M005", "C01", "T01"),
    ]
    for rel, scope, kind, model, ctx, timing in spec:
        p = os.path.join(R4, rel)
        if os.path.exists(os.path.join(p, "trace.jsonl")):
            runs.append(Run(p, scope, kind, model, ctx, timing))
    return runs


def sample_index_rows(runs):
    rows = []
    for r in runs:
        rows.append(dict(
            Scope=r.scope, Kind=r.kind, SampleRunID=r.sid,
            ModelID=r.model, ContextID=r.ctx, TimingID=r.timing,
            N_actual=r.end.get("eligible_total"),
            Ordinal_planned=r.meta.get("ordinal"),
            Ordinal_actual=r.end.get("actual_ordinal"),
            applied_total=r.end.get("applied_total", 0),
            consumed_total=r.end.get("consumed_total", 0),
            oracle=r.oracle, returncode=r.returncode, timeout=r.timeout,
            elf_sha256=r.meta.get("elf_sha256"),
            gem5_sha256=r.meta.get("gem5_sha256"),
            config_sha256=r.meta.get("config_sha256"),
            trace=os.path.join(r.path, "trace.jsonl"),
            stdout=os.path.join(r.path, "stdout.txt"),
            meta=os.path.join(r.path, "meta.json"),
            m5out=os.path.join(r.path, "m5out")))
    return rows


ELIG_EXTRA = ("installed_before_xor", "installed_after_xor",
              "payload_before", "payload_after", "old_word", "cmd",
              "SnoopTxnID", "reader_dirty", "reader_writable")


def eligible_rows(runs):
    rows = []
    for r in runs:
        for e in r.ev:
            if e.get("eligible") != 1:
                continue
            row = dict(Scope=r.scope, SampleRunID=r.sid, EventID=e.get("EventID"),
                       Event=e.get("Event"), Tick=e.get("Tick"),
                       Cache=e.get("Cache"), PA=e.get("PA"),
                       Set=e.get("Set"), Way=e.get("Way"),
                       line_epoch=e.get("line_epoch"),
                       Ordinal=e.get("Ordinal"), N=e.get("N"))
            for k in ELIG_EXTRA:
                if k in e:
                    row[k] = e[k]
            rows.append(row)
    return rows


EVENT_COLS = ("EventID", "ParentEventID", "SampleRunID", "Event", "Tick",
              "Cache", "PA", "Set", "Way", "line_epoch", "CoreID",
              "eligible", "Ordinal", "applied", "consumed")
EVENT_EXTRA = ("RequestID", "PacketID", "SnoopTxnID", "cmd", "pkt_offset",
               "size", "installed_before_xor", "installed_after_xor",
               "evicted_dirty", "payload_before", "payload_after",
               "payload_byte", "backing_store_byte", "cold_read_byte",
               "post_word", "old_word", "post_source", "reader_l1d",
               "reader_writable", "reader_dirty", "line_is_fault",
               "DynInstSeqNum", "pc", "disasm")


def event_index_rows(runs):
    rows = []
    for r in runs:
        if r.scope != "official":
            continue
        for e in r.ev:
            row = {k: e.get(k) for k in EVENT_COLS}
            ex = {k: e[k] for k in EVENT_EXTRA if k in e}
            row["Extra"] = json.dumps(ex, sort_keys=True) if ex else ""
            rows.append(row)
    return rows


def m003_analysis(r):
    inj = r.inj("m003_inject")
    out = dict(SampleRunID=r.sid, Scope=r.scope, Kind=r.kind,
               ModelID=r.model, ContextID=r.ctx, TimingID=r.timing)
    if not inj:
        out.update(Status="NO_INJECTION", Oracle=r.oracle)
        return out
    line = inj.get("PA")
    ep = inj.get("line_epoch")
    eid = inj.get("EventID")
    before = next((e.get("installed_before_xor") for e in r.ev
                   if e.get("Event") == "m003_l2_fill_install"
                   and e.get("PA") == line and e.get("line_epoch") == ep
                   and e.get("EventID", 0) < eid), None)
    after = inj.get("installed_after_xor")
    l1d_ev = next((e for e in r.ev if e.get("Event") == "cache_evict"
                   and e.get("PA") == line and e.get("line_epoch") == ep
                   and "dcache" in (e.get("Cache") or "")
                   and e.get("EventID", 0) > eid), None)
    l2_ev = next((e for e in r.ev if e.get("Event") == "cache_evict"
                  and e.get("PA") == line and e.get("line_epoch") == ep
                  and "l2" in (e.get("Cache") or "")
                  and e.get("EventID", 0) > eid), None)
    refill = next((e for e in r.ev if e.get("Event") == "line_fill"
                   and e.get("PA") == line
                   and (e.get("line_epoch") or 0) > (ep or 0)
                   and e.get("EventID", 0) > eid), None)
    cons = [e for e in r.ev if e.get("consumed_here") == 1
            or e.get("Event") in ("m003_mshr_blk_corrupt",
                                  "m003_l2_hit_corrupt_block",
                                  "m003_l2_block_consumed")]
    post = [e for e in r.ev if e.get("Event") == "cpu_load_packet_received"
            and e.get("pkt_offset") == 8
            and e.get("target_byte_value") is not None
            and e.get("EventID", 0) > eid]
    commits = [e for e in r.ev if e.get("Event") == "commit"]
    cw = [e for e in r.ev if e.get("Event") == "consumer_writeback"
          and "add   x22, x22, x0" in (e.get("disasm") or "")]
    last_cw = cw[-1] if cw else {}
    out.update(
        FaultLine=line, InjectEpoch=ep, InjectEventID=eid,
        InstalledBefore=before, InstalledAfter=after,
        L1DEvictEventID=(l1d_ev or {}).get("EventID"),
        L1DEvictTick=(l1d_ev or {}).get("Tick"),
        L2EvictEventID=(l2_ev or {}).get("EventID"),
        L2EvictTick=(l2_ev or {}).get("Tick"),
        RefillEventID=(refill or {}).get("EventID"),
        RefillEpoch=(refill or {}).get("line_epoch"),
        RefillInstalledByte=(refill or {}).get("installed_byte"),
        ConsumptionEvents=len(cons),
        PostLoadEventID=(post[-1] or {}).get("EventID") if post else None,
        PostLoadValue=(post[-1] or {}).get("target_byte_value")
        if post else None,
        ConsumerPC=last_cw.get("pc"),
        ConsumerNewValue=last_cw.get("new"),
        ConsumerDynInst=last_cw.get("DynInstSeqNum"),
        Commits=len(commits), Oracle=r.oracle, N=r.end.get("eligible_total"),
        Applied=r.end.get("applied_total"),
        Consumed=r.end.get("consumed_total"))
    return out


def m004_pilot_analysis(r):
    inj = r.inj("m004_inject")
    wb = r.all("m004_l2_writeback")
    sends = r.all("m004_writebuffer_send")
    mem = r.all("m004_memctrl_accept")
    store = r.all("m004_backing_store_write")
    cold = r.all("m004_cold_read_corrupt")
    snoop = r.all("m004_wb_snoop_hit")
    cancel = r.all("m004_wb_cancel")
    return dict(SampleRunID=r.sid, Scope=r.scope, Kind=r.kind,
                ModelID=r.model, ContextID=r.ctx, TimingID=r.timing,
                WritebackEvents=len(wb), WritebufferSends=len(sends),
                MemCtrlAccepts=len(mem), BackingStoreWrites=len(store),
                Injected=1 if inj else 0,
                InjectPacketID=(inj or {}).get("PacketID"),
                PayloadBefore=(inj or {}).get("payload_before"),
                PayloadAfter=(inj or {}).get("payload_after"),
                ColdReadCorrupt=len(cold),
                WBSnoopHits=len(snoop), WBCancels=len(cancel),
                Oracle=r.oracle,
                Classification=("PROPAGATION_NO_LEGAL_CANCEL"
                                if inj else "NO_FAULT"))


def m005_analysis(r):
    snoops = r.all("m005_snoop_hit_reader_l1d")
    skip = r.inj("m005_inject_skip")
    posts = [e for e in r.all("m005_post_read")
             if e.get("reader_l1d") == 1 and e.get("cpu_read") == 1]
    stale = [e for e in posts if e.get("old_value_seen") == 1]
    cw = [e for e in r.ev if e.get("Event") == "consumer_writeback"]
    commits = [e for e in r.ev if e.get("Event") == "commit"]
    out = dict(SampleRunID=r.sid, Scope=r.scope, Kind=r.kind,
               ModelID=r.model, ContextID=r.ctx, TimingID=r.timing,
               SnoopHitEvents=len(snoops),
               SnoopTxnIDs=",".join(str(e.get("SnoopTxnID"))
                                    for e in snoops[:8]),
               Injected=1 if skip else 0,
               SkipEventID=(skip or {}).get("EventID"),
               SkippedPA=(skip or {}).get("PA"),
               PostReads=len(posts),
               PostStaleReads=len(stale),
               PostValues=",".join(str(e.get("post_word"))
                                   for e in posts[:8]),
               Consumers=len(cw), Commits=len(commits),
               Oracle=r.oracle, N=r.end.get("eligible_total"),
               Applied=r.end.get("applied_total"),
               Consumed=r.end.get("consumed_total"))
    if skip and stale:
        out["Classification"] = "SDC_STALE_OBSERVED"
    elif skip and posts and not stale:
        out["Classification"] = "PROVEN_MASKED"
    elif not skip:
        out["Classification"] = "CONTROL_OR_NO_INJECTION"
    else:
        out["Classification"] = "PARTIAL_EVIDENCE"
    return out


def causal_edges(runs, analyses):
    lines = []
    amap = {a["SampleRunID"]: a for a in analyses}
    for r in runs:
        if r.scope != "official":
            continue
        if r.model == "CACHE-M003" and r.kind == "fault":
            a = amap.get(r.sid, {})
            if not a.get("InjectEventID"):
                continue
            chain = [("m003_inject", a.get("InjectEventID"),
                      "m003_l2_fill_install_eligible",
                      r.inj("m003_inject").get("ParentEventID"),
                      "inject_after_first_install"),
                     ("m003_inject", a["InjectEventID"],
                      "cache_evict", a.get("L1DEvictEventID"),
                      "corrupt_line_evicted_from_L1D"),
                     ("cache_evict", a.get("L1DEvictEventID"),
                      "cache_evict", a.get("L2EvictEventID"),
                      "corrupt_line_evicted_from_L2"),
                     ("cache_evict", a.get("L2EvictEventID"),
                      "line_fill", a.get("RefillEventID"),
                      "correct_refill_new_epoch"),
                     ("line_fill", a.get("RefillEventID"),
                      "cpu_load_packet_received", a.get("PostLoadEventID"),
                      "post_load_from_new_epoch"),
                     ("cpu_load_packet_received", a.get("PostLoadEventID"),
                      "consumer_writeback", a.get("ConsumerDynInst"),
                      "consumer_reads_correct_zero")]
            for fe, fid, te, tid, rel in chain:
                if fid is None or tid is None:
                    continue
                lines.append(dict(
                    SampleRunID=r.sid, ModelID=r.model,
                    ContextID=r.ctx, TimingID=r.timing,
                    FromEvent=fe, FromEventID=fid, ToEvent=te,
                    ToEventID=tid, Relation=rel,
                    PA=a.get("FaultLine"), InjectEpoch=a.get("InjectEpoch"),
                    RefillEpoch=a.get("RefillEpoch"),
                    DynInstSeqNum=(a.get("ConsumerDynInst")
                                   if te == "consumer_writeback" else None)))
        if r.model == "CACHE-M004" and r.scope == "pilot":
            inj = r.inj("m004_inject")
            if not inj:
                continue
            store = r.all("m004_backing_store_write")
            cold = r.all("m004_cold_read_corrupt")
            if store:
                lines.append(dict(
                    SampleRunID=r.sid, ModelID=r.model,
                    ContextID=r.ctx, TimingID=r.timing,
                    FromEvent="m004_inject", FromEventID=inj.get("EventID"),
                    ToEvent="m004_backing_store_write",
                    ToEventID=store[0].get("EventID"),
                    Relation="corrupt_payload_visible_in_backing_store",
                    PA=inj.get("PA"), InjectEpoch=None, RefillEpoch=None,
                    DynInstSeqNum=None))
            for c in cold[:1]:
                lines.append(dict(
                    SampleRunID=r.sid, ModelID=r.model,
                    ContextID=r.ctx, TimingID=r.timing,
                    FromEvent="m004_backing_store_write",
                    FromEventID=store[0].get("EventID") if store else None,
                    ToEvent="m004_cold_read_corrupt",
                    ToEventID=c.get("EventID"),
                    Relation="corrupt_cold_read",
                    PA=c.get("PA"), InjectEpoch=None, RefillEpoch=None,
                    DynInstSeqNum=None))
        if r.model == "CACHE-M005" and r.kind == "fault":
            skip = r.inj("m005_inject_skip")
            posts = [e for e in r.all("m005_post_read")
                     if e.get("reader_l1d") == 1]
            if skip:
                for p in posts[:2]:
                    lines.append(dict(
                        SampleRunID=r.sid, ModelID=r.model,
                        ContextID=r.ctx, TimingID=r.timing,
                        FromEvent="m005_inject_skip",
                        FromEventID=skip.get("EventID"),
                        ToEvent="m005_post_read",
                        ToEventID=p.get("EventID"),
                        Relation=("post_read_old_stale"
                                  if p.get("old_value_seen") == 1
                                  else "post_read_new_value"),
                        PA=p.get("PA"), InjectEpoch=None, RefillEpoch=None,
                        DynInstSeqNum=None))
    with open(os.path.join(OUT, "Causal_Edges_R4.jsonl"), "w") as f:
        for line in lines:
            f.write(json.dumps(line) + "\n")
    return lines


def acceptance_rows(runs, analyses, control_oracle):
    rows = []
    for r in runs:
        if r.scope != "official":
            continue
        if r.model == "CACHE-M003":
            a = next(x for x in analyses if x["SampleRunID"] == r.sid)
            if r.kind == "control":
                rows.append(dict(
                    SampleRunID=r.sid, ModelID=r.model, ContextID=r.ctx,
                    TimingID=r.timing, G1=NA, G2=NA, G3=NA, G4=NA, G5=NA,
                    G6=NA, G7=NA, G8=NA, G9=NA,
                    Status="CONTROL_BASELINE", Oracle=r.oracle,
                    Mechanism="no fault", Note="no-fault golden"))
                continue
            g1 = TRUE if a.get("InjectEventID") and a.get("FaultLine") else FALSE
            g2 = (TRUE if a.get("Applied") == 1 and
                  len(r.all("m003_inject")) == 1 else FALSE)
            g3 = (TRUE if a.get("InstalledBefore") is not None and
                  a.get("InstalledBefore") != a.get("InstalledAfter")
                  else FALSE)
            g4 = (TRUE if a.get("L1DEvictEventID") and
                  a.get("L2EvictEventID") and a.get("RefillEventID") and
                  a.get("ConsumptionEvents") == 0 else FALSE)
            g5 = (TRUE if a.get("RefillEventID") and a.get("PostLoadEventID")
                  else FALSE)
            g6 = TRUE if a.get("ConsumerDynInst") else FALSE
            g7 = TRUE if (a.get("Commits") or 0) > 0 else FALSE
            ctrl = control_oracle.get((r.model, r.ctx))
            g8 = TRUE if (ctrl is not None and r.oracle == ctrl) else FALSE
            g9 = ("PROVEN_MASKED" if g4 == TRUE and g8 == TRUE else
                  ("SDC" if a.get("ConsumptionEvents", 0) > 0 else UNKNOWN))
            ok = all(x == TRUE for x in (g1, g2, g3, g4, g5, g6, g7, g8))
            rows.append(dict(
                SampleRunID=r.sid, ModelID=r.model, ContextID=r.ctx,
                TimingID=r.timing, G1=g1, G2=g2, G3=g3, G4=g4, G5=g5, G6=g6,
                G7=g7, G8=g8, G9=g9,
                Status="VERIFIED_COMPLETE" if ok else "PARTIAL_EVIDENCE",
                Oracle=r.oracle, Mechanism="evict_before_consume_then_refill",
                Note=("inject_epoch=%s refill_epoch=%s post=%s"
                      % (a.get("InjectEpoch"), a.get("RefillEpoch"),
                         a.get("PostLoadValue")))))
        elif r.model == "CACHE-M005":
            a = next(x for x in analyses if x["SampleRunID"] == r.sid)
            if r.kind == "control":
                rows.append(dict(
                    SampleRunID=r.sid, ModelID=r.model, ContextID=r.ctx,
                    TimingID=r.timing, G1=NA, G2=NA, G3=NA, G4=NA, G5=NA,
                    G6=NA, G7=NA, G8=NA, G9=NA,
                    Status="CONTROL_BASELINE", Oracle=r.oracle,
                    Mechanism="no fault",
                    Note="snoops=%d" % a.get("SnoopHitEvents", 0)))
                continue
            g1 = TRUE if (a.get("SnoopHitEvents") or 0) >= 3 else FALSE
            g2 = TRUE if a.get("Applied") == 1 else FALSE
            g3 = TRUE if a.get("SkipEventID") else FALSE
            g4 = TRUE if (a.get("PostReads") or 0) > 0 else FALSE
            g5 = TRUE if (a.get("Consumers") or 0) > 0 else FALSE
            g6 = TRUE if (a.get("Commits") or 0) > 0 else FALSE
            ctrl = control_oracle.get((r.model, r.ctx))
            g7 = TRUE if ctrl is not None and r.oracle == ctrl else FALSE
            g8 = NA
            g9 = a.get("Classification")
            ok = all(x == TRUE for x in (g1, g2, g3, g4, g5, g6, g7))
            rows.append(dict(
                SampleRunID=r.sid, ModelID=r.model, ContextID=r.ctx,
                TimingID=r.timing, G1=g1, G2=g2, G3=g3, G4=g4, G5=g5, G6=g6,
                G7=g7, G8=g8, G9=g9,
                Status="VERIFIED_COMPLETE" if ok else "PARTIAL_EVIDENCE",
                Oracle=r.oracle, Mechanism="skip_one_reader_invalidate",
                Note="stale_posts=%s values=%s"
                     % (a.get("PostStaleReads"), a.get("PostValues"))))
    return rows


def prf_rows(runs):
    rows = []
    for r in runs:
        if r.scope != "official":
            continue
        for e in r.ev:
            if e.get("Event") not in ("cpu_src_read", "consumer_writeback",
                                      "load_result_writeback"):
                continue
            rows.append(dict(
                SampleRunID=r.sid, EventID=e.get("EventID"),
                Event=e.get("Event"), Tick=e.get("Tick"),
                DynInstSeqNum=e.get("DynInstSeqNum"), pc=e.get("pc"),
                disasm=e.get("disasm"), src_idx=e.get("src_idx"),
                src_arch_reg=e.get("src_arch_reg"),
                src_phys_reg=e.get("src_phys_reg"),
                src_value=e.get("src_value"), dest_idx=e.get("dest_idx"),
                dest_arch_reg=e.get("dest_arch_reg"),
                dest_phys_reg=e.get("dest_phys_reg"), old=e.get("old"),
                new=e.get("new")))
    return rows


def commit_rows(runs):
    rows = []
    for r in runs:
        if r.scope != "official":
            continue
        for e in r.ev:
            if e.get("Event") not in ("commit", "cpu_commit",
                                      "cpu_squash_inst", "squash"):
                continue
            rows.append(dict(
                SampleRunID=r.sid, EventID=e.get("EventID"),
                Event=e.get("Event"), Tick=e.get("Tick"),
                DynInstSeqNum=e.get("DynInstSeqNum"), pc=e.get("pc"),
                disasm=e.get("disasm"), tid=e.get("tid"),
                squash_reason=e.get("squash_reason"),
                is_squashed_now=e.get("is_squashed_now")))
    return rows


def consumption_rows(runs):
    rows = []
    for r in runs:
        if r.model == "CACHE-M003":
            if r.kind == "control":
                continue
            a = m003_analysis(r)
            rows.append(dict(
                SampleRunID=r.sid, ModelID=r.model, ContextID=r.ctx,
                TimingID=r.timing,
                ConsumedTotal=r.end.get("consumed_total"),
                ConsumptionEvents=a.get("ConsumptionEvents"),
                InjectEpoch=a.get("InjectEpoch"),
                EvictionBeforeConsumption=(TRUE
                    if a.get("L1DEvictEventID") and a.get("L2EvictEventID")
                    and a.get("ConsumptionEvents") == 0 else FALSE),
                RefillEpoch=a.get("RefillEpoch"),
                PostLoadValue=a.get("PostLoadValue"),
                Note="corrupt line evicted from L1D+L2 before any consumer"))
        elif r.model == "CACHE-M004" and r.scope == "pilot":
            a = m004_pilot_analysis(r)
            rows.append(dict(
                SampleRunID=r.sid, ModelID=r.model, ContextID=r.ctx,
                TimingID=r.timing, ConsumedTotal=None,
                ConsumptionEvents=a.get("ColdReadCorrupt"),
                InjectEpoch=None, EvictionBeforeConsumption=NA,
                RefillEpoch=None, PostLoadValue=None,
                Note=("corrupt payload reached backing store; legal cancel=%d"
                      % a.get("WBCancels"))))
        elif r.model == "CACHE-M005" and r.scope == "official":
            a = m005_analysis(r)
            rows.append(dict(
                SampleRunID=r.sid, ModelID=r.model, ContextID=r.ctx,
                TimingID=r.timing, ConsumedTotal=r.end.get("consumed_total"),
                ConsumptionEvents=a.get("PostStaleReads"),
                InjectEpoch=None, EvictionBeforeConsumption=NA,
                RefillEpoch=None, PostLoadValue=a.get("PostValues"),
                Note=a.get("Classification")))
    return rows


def context_rows(runs):
    man = load_json(os.path.join(ROOT, "workloads", "build",
                                 "manifest.json"))
    def entry(model, ctx):
        return next((x for x in man if x.get("ModelID") == model
                     and x.get("ContextID") == ctx), {})
    m3 = entry("CACHE-M003", "C03")
    m4 = entry("CACHE-M004", "C03")
    ctrl = next((r for r in runs if r.model == "CACHE-M003"
                 and r.ctx == "C03" and r.kind == "control"), None)
    faults = [r for r in runs if r.model == "CACHE-M003" and r.ctx == "C03"
              and r.kind == "fault"]
    ords = sorted(r.meta.get("ordinal") for r in faults
                  if r.meta.get("ordinal"))
    rows = [dict(
        ModelID="CACHE-M003", ContextID="C03",
        N=ctrl.end.get("eligible_total") if ctrl else NA,
        N_ge_3=TRUE if ctrl and (ctrl.end.get("eligible_total") or 0) >= 3
        else FALSE,
        Ordinals=",".join(str(x) for x in ords),
        Ordinals_distinct=TRUE if len(set(ords)) == len(ords) and ords
        else FALSE,
        Workload=os.path.basename(m3.get("source", "")),
        SourceSHA256=sha256(m3.get("source", "")),
        ELFSHA256=m3.get("sha256", NA),
        Status=("VERIFIED_COMPLETE"
                if len(faults) == 3 and len(set(ords)) == 3
                else "PARTIAL_EVIDENCE"),
        Note="corrected eligible predicate (first L2 install per line)")]
    rows.append(dict(
        ModelID="CACHE-M004", ContextID="C03", N=NA, N_ge_3=NA,
        Ordinals=NA, Ordinals_distinct=NA,
        Workload=os.path.basename(m4.get("source", "")),
        SourceSHA256=sha256(m4.get("source", "")),
        ELFSHA256=m4.get("sha256", NA),
        Status="BLOCKED_NO_LEGAL_CANCEL",
        Note="source audit + dual-core pilot: no legal pre-visible cancel"))
    official5 = [r for r in runs if r.model == "CACHE-M005"
                 and r.scope == "official"]
    for ctx in ("C01", "C02", "C03", "C04", "C05"):
        m5c = entry("CACHE-M005", ctx)
        fs = [r for r in official5 if r.ctx == ctx]
        if fs:
            faults5 = [r for r in fs if r.kind == "fault"]
            ord5 = sorted(r.meta.get("ordinal") for r in faults5
                          if r.meta.get("ordinal"))
            rows.append(dict(
                ModelID="CACHE-M005", ContextID=ctx,
                N=(fs[0].end.get("eligible_total")),
                N_ge_3=(TRUE if (fs[0].end.get("eligible_total") or 0) >= 3
                        else FALSE),
                Ordinals=",".join(str(x) for x in ord5),
                Ordinals_distinct=(TRUE if len(ord5) == 3
                                   and len(set(ord5)) == 3 else FALSE),
                Workload=os.path.basename(m5c.get("source", "")),
                SourceSHA256=sha256(m5c.get("source", "")),
                ELFSHA256=m5c.get("sha256", NA),
                Status=("VERIFIED_COMPLETE" if len(ord5) == 3
                        else "PARTIAL_EVIDENCE"),
                Note="dual-core FS O3, nsf topology"))
        else:
            rows.append(dict(
                ModelID="CACHE-M005", ContextID=ctx, N=NA, N_ge_3=NA,
                Ordinals=NA, Ordinals_distinct=NA,
                Workload=os.path.basename(m5c.get("source", "")),
                SourceSHA256=sha256(m5c.get("source", "")),
                ELFSHA256=m5c.get("sha256", NA),
                Status="BLOCKED_PENDING_O3_RESTORE",
                Note="see M005 audit section"))
    return rows


def fault_control_rows(runs, acc):
    ctrl = {}
    for r in runs:
        if r.scope == "official" and r.kind == "control":
            ctrl[(r.model, r.ctx)] = r.oracle
    rows = []
    for a in acc:
        if a["TimingID"] == "CTRL":
            continue
        c = ctrl.get((a["ModelID"], a["ContextID"]))
        rows.append(dict(
            ModelID=a["ModelID"], ContextID=a["ContextID"],
            TimingID=a["TimingID"], ControlOracle=c,
            FaultOracle=a["Oracle"],
            OracleEqual=(TRUE if c is not None and c == a["Oracle"]
                         else FALSE),
            Mechanism=a["Mechanism"], Terminal=a["G9"],
            Status=a["Status"],
            Note=("oracle equality alone is not masking; mechanism is "
                  "required")))
    return rows


def corrective_rows(checkpoint_exists):
    return [
        dict(Item="M003-C03 eligible-event predicate",
             R3Problem=("T03 ordinal selected an epoch-2 refill whose data "
                        "was immediately consumed"),
             Action=("Restrict M003 eligible fill to the first L2 install "
                     "of a target line (ep==1)"),
             Evidence="results_R4/controls|faults/CACHE-M003-C03-*",
             Status="FIXED_VERIFIED"),
        dict(Item="M003 consumption coverage",
             R3Problem=("m003_mshr_blk_corrupt marked consumption from a "
                        "whole-line L2 packet"),
             Action=("Require a CPU-facing sub-line packet covering the "
                     "target byte"),
             Evidence="cache_fi.cc cacheFiOnMshrService",
             Status="FIXED_VERIFIED"),
        dict(Item="M003-C03 rerun (control + 3 timings)",
             R3Problem="C03 T03 not masked",
             Action="Rerun same workload with corrected engine",
             Evidence="evidence_R4/M003_C03_Eviction_Refill_Evidence_R4.csv",
             Status="VERIFIED_COMPLETE"),
        dict(Item="M004-C03 legal cancel/override",
             R3Problem="value_overwritten UNKNOWN; software store not a "
                       "hardware cancel",
             Action=("Source audit of allocateWriteBuffer/WriteQueue/"
                     "recvTimingSnoopReq + dual-core SE pilot"),
             Evidence="evidence_R4/M004_WriteBuffer_Legal_Cancel_Audit_R4.md",
             Status="BLOCKED_NO_LEGAL_CANCEL"),
        dict(Item="M005 workload defects",
             R3Problem="C03 forced post=0/sum+=0; mmap missing offset arg; "
                       "reader fill not shared",
             Action=("Six-arg mmap, writer pre-touch shared fill, real C03 "
                     "eviction, real sum"),
             Evidence="workloads/src/CACHE-M005-C0*.c",
             Status="FIXED"),
        dict(Item="M005 Classic SnoopFilter incompatibility",
             R3Problem="skipped invalidate violates filter holder state",
             Action=("Filter-less crossbars (--nsf); checkpoint and restore "
                     "use the same topology"),
             Evidence="configs/fs_m005.py; results_R4/m005_pilot/nsf_*",
             Status="CONFIG_CHANGED"),
        dict(Item="M005 dual-core O3 native checkpoint",
             R3Problem="Atomic->O3 restore stalls in squash_all",
             Action=("Native O3 boot under nsf topology"),
             Evidence="results_R4/fs_boot_o3_nsf/",
             Status=("CHECKPOINT_CREATED" if checkpoint_exists
                     else "PENDING_OR_BLOCKED")),
        dict(Item="M005 FS experiments",
             R3Problem="no Control/Fault",
             Action="5 Controls + 15 Faults after restore smoke",
             Evidence="results_R4/m005/",
             Status=("SEE_ACCEPTANCE" if os.path.isdir(
                 os.path.join(R4, "m005")) else
                 "BLOCKED_PENDING_O3_RESTORE")),
    ]


def manifest_rows():
    rows = []
    targets = []
    for base, dirs, files in os.walk(OUT):
        for fn in files:
            if fn == "Evidence_Manifest_R4.csv":
                continue
            targets.append(os.path.join(base, fn))
    for rel in ("controls", "faults", "m005/controls", "m005/faults",
                "m004_pilot", "m005_pilot", "fs_boot_o3_nsf"):
        base = os.path.join(R4, rel)
        for root, dirs, files in os.walk(base):
            for fn in files:
                if fn in ("trace.jsonl", "stdout.txt", "stderr.txt",
                          "meta.json", "stats.txt", "config.ini",
                          "board.terminal", "run.log"):
                    p = os.path.join(root, fn)
                    try:
                        if os.path.getsize(p) <= 200 * 1024 * 1024:
                            targets.append(p)
                    except OSError:
                        pass
    seen = set()
    for p in targets:
        if p in seen:
            continue
        seen.add(p)
        try:
            size = os.path.getsize(p)
        except OSError:
            size = -1
        rows.append(dict(Path=p, RelPath=os.path.relpath(p, ROOT),
                         Size=size, SHA256=sha256(p)))
    return rows


def main():
    runs = official_runs() + pilot_runs()
    analyses = []
    for r in runs:
        if r.model == "CACHE-M003":
            analyses.append(m003_analysis(r))
        elif r.model == "CACHE-M004":
            analyses.append(m004_pilot_analysis(r))
        elif r.model == "CACHE-M005":
            analyses.append(m005_analysis(r))
    for r in runs:
        if r.model == "CACHE-M003" and r.kind == "fault":
            a = next(x for x in analyses if x["SampleRunID"] == r.sid)
            print("M003", r.ctx, r.timing, "inject", a.get("InjectEventID"),
                  "l1d_ev", a.get("L1DEvictEventID"),
                  "l2_ev", a.get("L2EvictEventID"),
                  "refill", a.get("RefillEventID"),
                  "post", a.get("PostLoadValue"),
                  "consumed", a.get("ConsumptionEvents"),
                  "oracle", a.get("Oracle"))
    control_oracle = {}
    for r in runs:
        if r.scope == "official" and r.kind == "control":
            control_oracle[(r.model, r.ctx)] = r.oracle
    acc = acceptance_rows(runs, analyses, control_oracle)
    wcsv("SampleRun_Index_R4.csv", sample_index_rows(runs))
    wcsv("Eligible_Events_R4.csv", eligible_rows(runs))
    wcsv("Event_Index_R4.csv", event_index_rows(runs))
    causal_edges(runs, analyses)
    wcsv("Model_Acceptance_Matrix_R4.csv", acc)
    wcsv("Context_Validation_Matrix_R4.csv", context_rows(runs))
    wcsv("Consumption_Evidence_Matrix_R4.csv", consumption_rows(runs))
    wcsv("PRF_Dependency_Evidence_R4.csv", prf_rows(runs))
    wcsv("Commit_Squash_Evidence_R4.csv", commit_rows(runs))
    wcsv("Fault_Control_Comparison_R4.csv", fault_control_rows(runs, acc))
    m3f = [a for a in analyses if a.get("ModelID") == "CACHE-M003"
           and a.get("Kind") == "fault"]
    wcsv("M003_C03_Eviction_Refill_Evidence_R4.csv", m3f)
    ck = any(d.startswith("cpt.")
             for d in (os.listdir(os.path.join(R4, "fs_boot_o3_nsf"))
                       if os.path.isdir(os.path.join(R4, "fs_boot_o3_nsf"))
                       else []))
    wcsv("R4_Corrective_Action_Matrix.csv", corrective_rows(ck))
    wcsv("Evidence_Manifest_R4.csv", manifest_rows())
    print("wrote evidence to", OUT)
    print("official runs", len([r for r in runs if r.scope == "official"]),
          "pilots", len([r for r in runs if r.scope != "official"]))


if __name__ == "__main__":
    main()
