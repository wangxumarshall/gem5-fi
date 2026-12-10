#!/usr/bin/env python3
"""
validate_ras_divergence.py (v5.2.2) — per-event RAS divergence audit.

Outputs ONE record per ras_sidecar_divergence trace event (not just a count),
plus a 12-sample summary and an empty-pop -> divergence correlation file.

Divergence classification (frozen taxonomy, see 01_reports):
  NONE                             : no divergence
  PREEXISTING_NATIVE_ENTRY         : native has an entry the sidecar never tracked
  NATIVE_USEDENTRIES_OVERCOUNT     : native usedEntries +1 (empty-pop restore), source-causal
  LOGICAL_ENTRY_TRACKING_DIVERGENCE: sidecar logical depth differs from native depth
  UNEXPLAINED_DEPTH_DIFFERENCE     : no attributed cause

Every ras_sidecar_divergence event directly records a sidecar-vs-native depth
difference and is therefore classified LOGICAL_ENTRY_TRACKING_DIVERGENCE. Its
causal root (native usedEntries +1) is the empty-pop -> ras.cc::AddrStack::restore()
mechanism, which is SOURCE_INFERRED (no ras_restore event is emitted for an empty
pop), never a fabricated trace link.

Evidence levels (strict, section 3.5):
  TRACE_DIRECT                : the divergence event itself (observed in trace).
  SOURCE_INFERRED             : causal link established from ras.cc source only.
  TRACE_AND_SOURCE_CORRELATED : trace record + source evidence form one link.
  UNLINKED                    : no per-event causal link established.

Fields NOT carried by the raw ras_sidecar_divergence event (kept null, never
fabricated, listed in ``missing_fields``):
  * history_id / push_id  : the divergence event does not carry identity fields.
  * related_squash_seq    : no trace squash carries the empty-pop's restore.
  * related_restore_history_id : no ras_restore for the empty pop exists in trace.

Default --raw-data-dir is resolved relative to the script location
(<package>/03_raw_data/faults); works from any CWD, no round3/round4 dependency.
"""
import argparse, csv, json, subprocess
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
PACKAGE_ROOT = SCRIPT_DIR.parent.parent
DEFAULT_RAW_DATA = str(PACKAGE_ROOT / "03_raw_data" / "faults")
DEFAULT_OUT_DIR = str(PACKAGE_ROOT / "05_validation")

# Frozen M004 target RET PC + symbol (from final ELF disassembly).
CTX_RET = {
    "C01": dict(ret_pc="0x400160", symbol="b004_callee: ret"),
    "C02": dict(ret_pc="0x400198", symbol="b004_c02_outer: ret"),
    "C04": dict(ret_pc="0x4001f8", symbol="b004_c04_mid: ret"),
    "C05": dict(ret_pc="0x400230", symbol="b004_c05_callee: ret"),
}
SAMPLE_NAMES = ([f"BPU-M004-C0{c}-{t}-F" for c in "124" for t in ("T01", "T02", "T03")]
                + [f"BPU-M004-C05-{t}-F-R5" for t in ("T01", "T02", "T03")])


def read_evs(path):
    p = Path(path)
    if p.suffix == ".zst":
        r = subprocess.run(["zstd", "-d", "-q", "-c", str(p)], capture_output=True, check=False)
        if r.returncode != 0:
            raise RuntimeError(f"zstd decompress failed: {path}")
        text = r.stdout.decode("utf-8", errors="replace")
    else:
        text = p.read_text(errors="replace")
    evs = []
    for i, line in enumerate(text.splitlines(), 1):
        line = line.strip()
        if not line:
            continue
        try:
            d = json.loads(line)
        except Exception as e:
            raise RuntimeError(f"JSONL parse error at line {i} in {path}: {e}")
        d["trace_line_no"] = i
        evs.append(d)
    return evs


def find_trace(raw_dir, name):
    d = Path(raw_dir) / name
    if not d.exists():
        return None
    for fn in ("bpu_trace.jsonl.zst", "bpu_trace.jsonl"):
        if (d / fn).exists():
            return d / fn
    return None


def latest_empty_pop_before(seq, empty_pop_seqs):
    """Most recent empty-pop seq strictly before ``seq`` (source-inferred causal root)."""
    cands = [s for s in empty_pop_seqs if s < seq]
    return cands[-1] if cands else None


def process(name, raw_dir):
    tf = find_trace(raw_dir, name)
    if tf is None:
        return dict(run=name, context=name.split("-")[2], status="TRACE_MISSING",
                    events=[], empty_pops=[])
    evs = read_evs(tf)
    ctx = name.split("-")[2]
    ret_cfg = CTX_RET[ctx]

    # 1) empty-pops first (needed for per-event divergence correlation).
    empty_pops = []
    for e in evs:
        if (e.get("type") == "predict" and e.get("pc") == ret_cfg["ret_pc"]
                and e.get("provider") == "NoTarget" and e.get("pred_taken") is False):
            s = e.get("seq")
            restore = next((x for x in evs if x.get("type") == "ras_restore" and x.get("seq") == s), None)
            fetch = next((x for x in evs if x.get("type") == "fetch_inst_create" and x.get("seq") == s), None)
            empty_pops.append(dict(
                trace_line_no=e.get("trace_line_no"), dyninst_seq=s,
                pc=e.get("pc"), tick=e.get("tick"),
                provider=e.get("provider"), pred_taken=e.get("pred_taken"),
                pred_target=e.get("pred_target"),
                resolved_symbol=ret_cfg["symbol"], mnemonic="ret",
                role=e.get("role"),
                corresponding_fetch_line_no=(fetch.get("trace_line_no") if fetch else None),
                corresponding_restore_line_no=(restore.get("trace_line_no") if restore else None),
                restore_correlation_status=("TRACE_DIRECT" if restore else "SOURCE_INFERRED"),
                evidence_level="TRACE_DIRECT",
            ))
    ep_seqs = [ep["dyninst_seq"] for ep in empty_pops if ep["dyninst_seq"] is not None]

    # 2) per-event divergence records.
    div_events = []
    for e in evs:
        if e.get("type") != "ras_sidecar_divergence":
            continue
        native = e.get("native_depth")
        sidecar = e.get("sidecar_depth")
        seq = e.get("seq")
        div_events.append(dict(
            sample_run_id=e.get("sample_run_id"),
            model=e.get("model"),
            context=e.get("context"),
            timing=e.get("timing"),
            trace_line_no=e.get("trace_line_no"),
            dyninst_seq=seq,
            history_id=None,               # not carried by this event
            push_id=None,                  # not carried by this event
            pc=e.get("pc"),
            tick=e.get("tick"),
            native_depth=native,
            sidecar_depth=sidecar,
            depth_delta=(native - sidecar if (native is not None and sidecar is not None) else None),
            divergence_type="LOGICAL_ENTRY_TRACKING_DIVERGENCE",
            op=e.get("op"),
            related_empty_pop_seq=latest_empty_pop_before(seq, ep_seqs),
            related_squash_seq=None,       # empty-pop restore has no trace squash link
            related_restore_history_id=None,
            correlation_status="SOURCE_INFERRED",  # causal root via ras.cc restore()
            evidence_level="TRACE_DIRECT",         # the divergence event itself is trace-recorded
        ))

    classification = "EMPTY_RAS_RETURN_NO_TARGET" if empty_pops else \
                     ("LOGICAL_ENTRY_TRACKING_DIVERGENCE" if div_events else "NONE")
    return dict(run=name, context=ctx, status="OK", events=div_events,
                empty_pops=empty_pops, classification=classification,
                divergence_event_count=len(div_events), empty_pop_count=len(empty_pops))


MISSING_FIELDS = {
    "history_id": "ras_sidecar_divergence event does not carry an identity field",
    "push_id": "ras_sidecar_divergence event does not carry an identity field",
    "related_squash_seq": "empty-pop restore is not squash-linked in the trace (no ras_restore)",
    "related_restore_history_id": "no ras_restore event exists for the empty pop",
}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw-data-dir", default=DEFAULT_RAW_DATA)
    ap.add_argument("--out-dir", default=DEFAULT_OUT_DIR)
    args = ap.parse_args()
    out = Path(args.out_dir); out.mkdir(parents=True, exist_ok=True)

    rows = [process(n, args.raw_data_dir) for n in SAMPLE_NAMES]

    # 1) per-event flat records (one divergence -> one record)
    all_events = []
    for r in rows:
        for e in r["events"]:
            all_events.append(e)
    with open(out / "M004_RAS_Divergence_AllEvents_v5_2_2.json", "w") as f:
        json.dump(dict(divergence_events=all_events, count=len(all_events),
                       missing_fields=MISSING_FIELDS,
                       note="one record per ras_sidecar_divergence event; related_empty_pop_seq "
                            "is a SOURCE_INFERRED causal root (most recent preceding empty pop)"),
                  f, indent=2)
    if all_events:
        fields = list(all_events[0].keys())
        with open(out / "M004_RAS_Divergence_AllEvents_v5_2_2.csv", "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=fields); w.writeheader(); w.writerows(all_events)

    # 2) 12-sample summary
    summary = [dict(run=r["run"], context=r["context"], status=r["status"],
                    classification=r["classification"],
                    divergence_event_count=r["divergence_event_count"],
                    empty_pop_count=r["empty_pop_count"]) for r in rows]
    with open(out / "M004_RAS_Divergence_Summary_All12_v5_2_2.json", "w") as f:
        json.dump(dict(samples=summary, count=len(summary),
                       total_divergence_events=sum(s["divergence_event_count"] for s in summary),
                       total_empty_pop_events=sum(s["empty_pop_count"] for s in summary)),
                  f, indent=2)
    with open(out / "M004_RAS_Divergence_Summary_All12_v5_2_2.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(summary[0].keys())); w.writeheader(); w.writerows(summary)

    # 3) empty-pop -> divergence correlation
    ep_rows = []
    for r in rows:
        for ep in r["empty_pops"]:
            ep_rows.append(dict(run=r["run"], context=r["context"], **ep))
    with open(out / "M004_RAS_EmptyPop_Divergence_Correlation_v5_2_2.json", "w") as f:
        json.dump(dict(empty_pop_records=ep_rows, count=len(ep_rows),
                       note="empty-pops are TRACE_DIRECT (provider=NoTarget RET predict); the "
                            "accompanying native usedEntries+1 restore is SOURCE_INFERRED "
                            "(ras.cc::AddrStack::restore(), no ras_restore event)"),
                  f, indent=2)
    if ep_rows:
        with open(out / "M004_RAS_EmptyPop_Divergence_Correlation_v5_2_2.csv", "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(ep_rows[0].keys())); w.writeheader(); w.writerows(ep_rows)

    for r in rows:
        print(f"  {r['run']}: {r['classification']} div_ev={r['divergence_event_count']} empty_pop={r['empty_pop_count']}")
    print(f"TOTAL divergence events = {sum(r['divergence_event_count'] for r in rows)}")
    print(f"TOTAL empty-pop events   = {sum(r['empty_pop_count'] for r in rows)}")


if __name__ == "__main__":
    main()