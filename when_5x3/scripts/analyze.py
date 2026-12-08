#!/usr/bin/env python3
"""Extract IFU propagation chains from raw IFU + IEX traces."""
import json, os, re, sys
from collections import defaultdict

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MAN = json.load(open(os.path.join(ROOT, "manifest.json")))
CASES = {c["sample_id"]: c for c in MAN["cases"]}
STATUS = json.load(open(os.path.join(ROOT, "campaign_status.json")))
OUT = os.path.join(ROOT, "propagation")
os.makedirs(OUT, exist_ok=True)

# All artifact paths in manifest/campaign_status/chains are stored relative to
# the when_5x3/ root so the archive is relocatable.  Resolve them here.
def _resolve(p):
    if not p:
        return p
    return p if os.path.isabs(p) else os.path.join(ROOT, p)

def _rel(p):
    if not p:
        return p
    ap = p if os.path.isabs(p) else os.path.join(ROOT, p)
    try:
        rp = os.path.relpath(ap, ROOT)
    except ValueError:
        return p
    return rp if not rp.startswith("..") else p

def jl(path):
    out = []
    if not os.path.exists(path):
        return out
    for line in open(path, errors="replace"):
        line = line.strip()
        if not line:
            continue
        try:
            out.append(json.loads(line))
        except Exception:
            pass
    return out

def index(ev):
    byseq = defaultdict(list)
    bypc = defaultdict(list)
    for e in ev:
        if "seq" in e:
            byseq[e["seq"]].append(e)
        if "pc" in e:
            try:
                bypc[int(e["pc"], 16)].append(e)
            except Exception:
                pass
    return byseq, bypc

def first(evs, name, **kw):
    for e in evs:
        if e.get("event") != name:
            continue
        ok = True
        for k, v in kw.items():
            if e.get(k) != v:
                ok = False
                break
        if ok:
            return e
    return None

def all_ev(evs, name, **kw):
    r = []
    for e in evs:
        if e.get("event") != name:
            continue
        if all(e.get(k) == v for k, v in kw.items()):
            r.append(e)
    return r

def hexint(v, d=0):
    try:
        return int(v, 16) if isinstance(v, str) else int(v)
    except Exception:
        return d

def target_seq(case, iev, xev, xbyseq, xbypc, role):
    model = case["model"]
    tpc = hexint(case["target_pc"])
    if role != "fault" and role != "pilot":
        if model == "M001":
            e = first(iev, "anchor_eligible")
        elif model == "M004":
            e = first(iev, "queue_head_eligible")
        else:
            cands = [x for x in iev if x.get("event") == "decoder_word" and
                     hexint(x.get("pc")) == tpc]
            e = cands[0] if cands else None
        return (e or {}).get("seq", 0), e, "control_first"
    if model == "M001":
        inj = first(iev, "inject")
        return (inj or {}).get("seq", 0), inj, "anchor_inject_seq"
    if model == "M002":
        inj = first(iev, "inject")
        tick = (inj or {}).get("tick", 0)
        cands = [e for e in iev if e.get("event") == "decoder_word" and
                 e.get("tick", 0) >= tick and hexint(e.get("pc")) == tpc]
        if not cands:
            return 0, inj, "no_decoder_word"
        return cands[0].get("seq", 0), inj, "decoder_word_seq"
    if model == "M003":
        inj = first(iev, "inject")
        cands = [e for e in iev if e.get("event") == "decoder_word" and
                 e.get("substituted") == 1]
        if not cands:
            cands = [e for e in iev if e.get("event") == "decoder_word" and
                     hexint(e.get("pc")) == tpc]
        return (cands[0].get("seq", 0) if cands else 0), inj, "decoder_word_seq"
    if model == "M004":
        arm = first(iev, "hold_arm")
        return (arm or {}).get("seq", 0), arm, "hold_arm_seq"
    return 0, None, "unknown"

def backend(xbyseq, seq):
    ev = xbyseq.get(seq, [])
    d = {"seq": seq}
    d["reg_alloc"] = [e for e in ev if e["event"] == "reg_alloc"]
    d["issue"] = [e for e in ev if e["event"] == "inst_issue"]
    d["exec_begin"] = [e for e in ev if e["event"] == "inst_exec_begin"]
    d["exec_end"] = [e for e in ev if e["event"] == "inst_exec_end"]
    d["reg_write"] = [e for e in ev if e["event"] == "reg_write"]
    d["writeback"] = [e for e in ev if e["event"] == "writeback"]
    d["commit"] = [e for e in ev if e["event"] == "commit"]
    d["squash"] = [e for e in ev if e["event"] == "squash"]
    return d

def squashed_seq(xev, seq):
    for e in xev:
        if e.get("event") != "squash":
            continue
        first_s = e.get("seq_first", 0); last_s = e.get("seq_last", 0)
        if first_s and last_s and first_s <= seq <= last_s:
            return e
        if e.get("squashed_seq") == seq:
            return e
    return None

def analyze_run(st):
    if st.get("Role") not in ("fault", "pilot", "control", "golden"):
        return None
    cid = st["SampleRunID"]
    m = re.match(r"^(M00[1-4]-C0[1-5])", cid)
    if not m or m.group(1) not in CASES:
        return None
    case = CASES[m.group(1)]
    ifu = jl(_resolve(st["TracePath"]))
    iex = jl(_resolve(st["IEXTracePath"]))
    xbyseq, xbypc = index(iex)
    seq, inj, how = target_seq(case, ifu, iex, xbyseq, xbypc, st.get("Role"))
    be = backend(xbyseq, seq) if seq else {}
    tpc = hexint(case["target_pc"])
    target_events = xbyseq.get(seq, [])
    target_pc_events = [e for e in target_events if hexint(e.get("pc")) == tpc]
    consumers = []
    for e in iex:
        if e.get("event") != "inst_exec_begin":
            continue
        for s in e.get("srcs", []) or []:
            if s.get("producer_seq") == seq:
                consumers.append({
                    "seq": e.get("seq"), "pc": e.get("pc"),
                    "opcode": e.get("opcode"), "arch": s.get("arch"),
                    "phys": s.get("phys"), "gen": s.get("gen"),
                    "value": s.get("value"),
                })
                break
    sq = squashed_seq(iex, seq) if seq else None
    committed = bool(be.get("commit"))
    # Primary, direct evidence: a front-end/Decode squash hook record that
    # names this exact DynInst seq.  This is strictly stronger than inferring
    # a squash from an older ROB branch_redirect whose observed range does not
    # actually contain the target (seq_first/seq_last track renamed insts only).
    decode_squash = None
    if seq:
        for e in ifu:
            if e.get("event") == "decode_squash" and e.get("seq") == seq:
                decode_squash = e
                break
    if decode_squash is not None and not committed:
        sq = decode_squash
    if seq and not committed and sq is None:
        inj_tick = (inj or {}).get("tick", 0)
        for e in iex:
            if e.get("event") != "squash":
                continue
            if e.get("reason") == "branch_redirect" and \
               e.get("tick", 0) >= inj_tick and \
               e.get("branch_seq", 0) and e.get("branch_seq", 0) < seq:
                sq = e
                break
    checks = {}
    if case["model"] == "M001":
        vpc = hexint(case["victim_pc"]); cpc = hexint(case["consumer_pc"])
        cseq = 0
        for e in iex:
            if e.get("event") == "inst_exec_begin" and hexint(e.get("pc")) == cpc \
               and e.get("seq", 0) > seq:
                cseq = e["seq"]; break
        v_ev = [e for e in iex if hexint(e.get("pc")) == vpc and
                seq < e.get("seq", 0) < (cseq or (seq + 10**9))]
        v_commit = [e for e in v_ev if e.get("event") == "commit"]
        c_exec = xbyseq.get(cseq, []) if cseq else []
        c_srcs = []
        for e in c_exec:
            if e.get("event") == "inst_exec_begin":
                c_srcs = e.get("srcs", [])
        cback = backend(xbyseq, cseq) if cseq else {}
        cwr = [w.get("new") for w in cback.get("reg_write", [])]
        checks = {"anchor_pc": "0x%016X" % tpc,
                  "anchor_commit": bool(be.get("commit")),
                  "victim_pc": "0x%016X" % vpc, "consumer_pc": "0x%016X" % cpc,
                  "consumer_backend": {k: v for k, v in cback.items() if v},
                  "consumer_reg_writes": cwr,
                  "consumer_seq": cseq,
                  "victim_events_between": len(v_ev),
                  "victim_commits_between": len(v_commit),
                  "victim_absent": len(v_ev) == 0,
                  "consumer_srcs": c_srcs,
                  "consumer_reads_victim": any(
                      s.get("producer_seq") == seq for s in (c_srcs or []))}
    elif case["model"] == "M002":
        fills = [e for e in ifu if e.get("event") == "inject" and
                 "installed_word" in e]
        fev = [e for e in ifu if e.get("event") == "fill_eligible"]
        prev_tick = 0
        sel_tick = (first(ifu, "inject") or {}).get("tick", 0)
        for e in fev:
            if e.get("tick", 0) < sel_tick:
                prev_tick = e.get("tick", 0)
        sq_between = [e for e in iex if e.get("event") == "squash" and
                      prev_tick < e.get("tick", 0) <= sel_tick]
        dws = [e for e in ifu if e.get("event") == "decoder_word" and
               e.get("seq") == seq]
        checks = {"fill_injection": fills[0] if fills else None,
                  "decoder_word_event": dws[0] if dws else None,
                  "decoder_word": dws[0].get("decoder_input_word") if dws else None,
                  "target_seq": seq,
                  "target_pc": "0x%016X" % tpc,
                  "target_commit": bool(be.get("commit")),
                  "target_reg_writes": [w.get("new") for w in be.get("reg_write", [])],
                  "squashes_between_prev_fill_and_B": len(sq_between),
                  "target_squashed": bool(sq)}
    elif case["model"] == "M003":
        dws = [e for e in ifu if e.get("event") == "decoder_word" and
               e.get("seq") == seq]
        donor_pc = hexint(case["donor_pc"])
        donor_commits = [e for e in iex if e.get("event") == "commit" and
                         hexint(e.get("pc")) == donor_pc]
        checks = {"decoder_word_event": dws[0] if dws else None,
                  "decoder_word": dws[0].get("decoder_input_word") if dws else None,
                  "target_commit": bool(be.get("commit")),
                  "target_reg_writes": [w.get("new") for w in be.get("reg_write", [])],
                  "donor_pc": "0x%016X" % donor_pc,
                  "donor_commit_count": len(donor_commits),
                  "target_squashed": bool(sq),
                  "decode_squash_event": decode_squash,
                  "backend_events_for_target": sorted(
                      {e.get("event") for e in be.get("reg_alloc", []) +
                       be.get("issue", []) + be.get("exec_begin", []) +
                       be.get("writeback", []) + be.get("commit", [])})}
    elif case["model"] == "M004":
        arm = first(ifu, "hold_arm"); rel = first(ifu, "hold_release")
        dr = [e for e in ifu if e.get("event") == "decode_receive" and
              e.get("seq") == seq]
        dre = dr[0] if dr else None
        checks = {"hold_arm": arm, "hold_release": rel, "decode_receive_event": dre,
                  "decode_receive_count": len(dr),
                  "target_commit_count": len([e for e in be.get("commit", [])
                                              if e.get("seq") == seq]),
                  "target_squashed": bool(sq),
                  "publish_count": (rel or {}).get("publish_count"),
                  "pop_count": (rel or {}).get("pop_count"),
                  "manual_hold_ticks": (rel or {}).get("manual_hold_ticks"),
                  "artificial_hold_ticks": ((rel or {}).get("due_tick", 0) -
                                            (rel or {}).get("eligible_tick", 0)),
                  "natural_backpressure_ticks": ((rel or {}).get("release_tick", 0) -
                                                 (rel or {}).get("due_tick", 0))}
    store_chain = extract_store_chain(case, ifu, iex, seq, be, checks, sq)
    chain = {
        "SampleRunID": cid, "ModelID": case["model"],
        "ContextID": case["context"], "TimingID": st["TimingID"],
        "Terminal": ("SQUASHED" if (sq and case["model"] != "M004" and
                     not committed) else st["Terminal"]),
        "OutputPairs": st.get("Pairs"),
        "ExpectedControl": case["expected_control_pair"],
        "ExpectedFault": case["expected_fault_pair"],
        "TargetOrdinal": st.get("TargetOrdinal"), "GoldenN": st.get("GoldenN"),
        "InjectionApplied": st.get("InjectionApplied"),
        "Invocation": how, "TargetSeq": seq, "InjectionEvent": inj,
        "Backend": {k: v for k, v in be.items() if v},
        "Consumers": consumers, "Squash": sq, "Checks": checks,
        "StoreChain": store_chain,
        "IFUKeyEvents": [e for e in ifu if e.get("event") in
                         ("anchor_eligible", "fill_eligible",
                          "word_select_eligible", "queue_head_eligible",
                          "inject", "decoder_word", "hold_arm",
                          "hold_release", "hold_cancel", "decode_receive")],
        "IEXTrace": _rel(st["IEXTracePath"]), "IFUTrace": _rel(st["TracePath"]),
        "DecodeSquash": decode_squash,
    }
    return chain

def extract_store_chain(case, ifu, iex, seq, be, ch, sq=None):
    """Follow the committed data path from the target/consumer to the final STR."""
    model = case["model"]
    if not seq:
        return {"status": "NO_SEQ"}
    if model == "M001":
        err_seq = ch.get("consumer_seq") or seq
    else:
        err_seq = seq
    if model == "M004":
        cons = []
        for e in iex:
            if e.get("event") == "inst_exec_begin" and e.get("seq", 0) > err_seq:
                try:
                    if int(e.get("pc", "0x0"), 16) == int(case["consumer_pc"], 16):
                        cons.append(e["seq"])
                except Exception:
                    pass
        consumer_seq = min(cons) if cons else 0
        anchor_seq = consumer_seq or err_seq
    else:
        consumer_seq = err_seq
        anchor_seq = err_seq
    commit_by_seq = defaultdict(list)
    wb_by_seq = defaultdict(list)
    for e in iex:
        if e.get("event") == "commit":
            commit_by_seq[e.get("seq")].append(e)
        elif e.get("event") == "writeback":
            wb_by_seq[e.get("seq")].append(e)
    error_commit = (commit_by_seq.get(err_seq) or [None])[0]
    error_wb = (wb_by_seq.get(err_seq) or [None])[0]
    target_commit = (commit_by_seq.get(seq) or [None])[0]
    target_wb = (wb_by_seq.get(seq) or [None])[0]
    target_rw = next((e for e in iex if e.get("event") == "reg_write" and
                      e.get("seq") == seq and e.get("arch") != 12), None)
    error_rw = next((e for e in iex if e.get("event") == "reg_write" and
                     e.get("seq") == err_seq and e.get("arch") != 12), None)
    if not commit_by_seq.get(err_seq) and not model == "M004":
        return {"status": "SQUASHED_NO_STORE", "error_seq": err_seq,
                "error_commit": None, "error_writeback": None,
                "store": None, "squash": sq}
    # first store issue after the error/consumer
    stores = [e for e in iex if e.get("event") == "inst_issue" and
              e.get("is_store") == 1 and e.get("seq", 0) > anchor_seq]
    if not stores:
        return {"status": "NO_STORE", "error_seq": err_seq}
    store = min(stores, key=lambda e: e["seq"])
    sseq = store["seq"]
    ma = next((e for e in iex if e.get("event") == "mem_access" and
               e.get("seq") == sseq), None)
    srcs = (ma or {}).get("srcs", []) or []
    data_src = next((x for x in srcs if x.get("arch") != 12), None)
    addr_src = next((x for x in srcs if x.get("arch") == 12), None)
    overwrite = None
    for e in iex:
        if e.get("event") == "reg_write" and e.get("arch") != 12 and \
           anchor_seq < e.get("seq", 0) < sseq and \
           e.get("new") == "0x0000000000000055":
            overwrite = e
            break
    # follow producer links backwards from the store data source
    chain = []
    cur = data_src.get("producer_seq") if data_src else None
    seen = set()
    while cur and cur not in seen and len(chain) < 10:
        seen.add(cur)
        eb = next((e for e in iex if e.get("event") == "inst_exec_begin" and
                   e.get("seq") == cur), None)
        rw = next((e for e in iex if e.get("event") == "reg_write" and
                   e.get("seq") == cur and e.get("arch") != 12), None)
        chain.append({"seq": cur,
                      "pc": (eb or {}).get("pc") or (rw or {}).get("pc"),
                      "opcode": (eb or {}).get("opcode") or (rw or {}).get("opcode"),
                      "phys": (rw or {}).get("phys"),
                      "gen": (rw or {}).get("gen"),
                      "value": (rw or {}).get("new"),
                      "commit_event_id": ((commit_by_seq.get(cur) or [{}])[0]).get("event_id"),
                      "commit_tick": ((commit_by_seq.get(cur) or [{}])[0]).get("tick"),
                      "writeback_event_id": ((wb_by_seq.get(cur) or [{}])[0]).get("event_id"),
                      "writeback_tick": ((wb_by_seq.get(cur) or [{}])[0]).get("tick")})
        if cur == err_seq:
            break
        ds = None
        for x in ((eb or {}).get("srcs") or []):
            if x.get("arch") != 12:
                ds = x
                break
        cur = ds.get("producer_seq") if ds else None
    cons_rw = next((e for e in iex if e.get("event") == "reg_write" and
                    e.get("seq") == consumer_seq and e.get("arch") != 12), None)
    cons_eb = next((e for e in iex if e.get("event") == "inst_exec_begin" and
                    e.get("seq") == consumer_seq), None)
    cons_wb = (wb_by_seq.get(consumer_seq) or [None])[0]
    cons_cm = (commit_by_seq.get(consumer_seq) or [None])[0]
    return {
        "status": "OBSERVED",
        "error_seq": err_seq,
        "consumer": {"seq": consumer_seq,
                     "pc": (cons_eb or {}).get("pc"),
                     "phys": (cons_rw or {}).get("phys"),
                     "gen": (cons_rw or {}).get("gen"),
                     "value": (cons_rw or {}).get("new"),
                     "write_event_id": (cons_rw or {}).get("event_id"),
                     "writeback_event_id": (cons_wb or {}).get("event_id"),
                     "commit_event_id": (cons_cm or {}).get("event_id")},
        "error_commit_event_id": (error_commit or {}).get("event_id"),
        "error_writeback_event_id": (error_wb or {}).get("event_id"),
        "target_seq": seq,
        "target": {"phys": (target_rw or {}).get("phys"),
                   "gen": (target_rw or {}).get("gen"),
                   "value": (target_rw or {}).get("new"),
                   "write_event_id": (target_rw or {}).get("event_id"),
                   "write_tick": (target_rw or {}).get("tick"),
                   "writeback_event_id": (target_wb or {}).get("event_id"),
                   "writeback_tick": (target_wb or {}).get("tick"),
                   "commit_event_id": (target_commit or {}).get("event_id"),
                   "commit_tick": (target_commit or {}).get("tick")},
        "error": {"seq": err_seq,
                  "phys": (error_rw or {}).get("phys"),
                  "gen": (error_rw or {}).get("gen"),
                  "value": (error_rw or {}).get("new"),
                  "write_event_id": (error_rw or {}).get("event_id"),
                  "write_tick": (error_rw or {}).get("tick"),
                  "writeback_event_id": (error_wb or {}).get("event_id"),
                  "writeback_tick": (error_wb or {}).get("tick"),
                  "commit_event_id": (error_commit or {}).get("event_id"),
                  "commit_tick": (error_commit or {}).get("tick")},
        "consumer_seq": consumer_seq,
        "overwrite": ({k: overwrite.get(k) for k in
                       ("event_id", "seq", "pc", "phys", "gen", "new", "tick")}
                      if overwrite else None),
        "overwrite_commit_event_id":
            ((commit_by_seq.get(overwrite.get("seq")) or [{}])[0]).get("event_id")
            if overwrite else None,
        "overwrite_commit_tick":
            ((commit_by_seq.get(overwrite.get("seq")) or [{}])[0]).get("tick")
            if overwrite else None,
        "store": {"seq": sseq, "pc": store.get("pc"),
                  "issue_event_id": store.get("event_id"),
                  "issue_tick": store.get("tick"),
                  "mem_access_event_id": (ma or {}).get("event_id"),
                  "mem_tick": (ma or {}).get("tick"),
                  "eff_addr": (ma or {}).get("eff_addr"),
                  "data_src": data_src, "addr_src": addr_src,
                  "writeback_event_id":
                      ((wb_by_seq.get(sseq) or [{}])[0]).get("event_id"),
                  "writeback_tick":
                      ((wb_by_seq.get(sseq) or [{}])[0]).get("tick"),
                  "commit_event_id":
                      ((commit_by_seq.get(sseq) or [{}])[0]).get("event_id"),
                  "commit_tick":
                      ((commit_by_seq.get(sseq) or [{}])[0]).get("tick")},
        "data_chain": chain,
    }


def main():
    chains = []
    for st in STATUS:
        ch = analyze_run(st)
        if ch:
            chains.append(ch)
            p = os.path.join(OUT, ch["SampleRunID"] + ".json")
            json.dump(ch, open(p, "w"), indent=2)
    json.dump(chains, open(os.path.join(ROOT, "chains.json"), "w"), indent=2)
    print("chains:", len(chains))
    for m in ("M001", "M002", "M003", "M004"):
        sub = [c for c in chains if c["ModelID"] == m]
        print(m, len(sub), sorted({c["Terminal"] for c in sub}))

if __name__ == "__main__":
    main()
