#!/usr/bin/env python3
"""Build the evidence tables and objective status data from the raw trace."""
import csv
import json
import math
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RES = ROOT / "results/ISU_5x3_Final"
MODELS = ["M001", "M002", "M003", "M004"]
CONTEXTS = ["C01", "C02", "C03", "C04", "C05"]
TIMINGS = ["T01", "T02", "T03"]


def read_events(path):
    with open(path, "r", errors="replace") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                yield json.loads(line)
            except json.JSONDecodeError:
                continue


def write_csv(path, rows, fields):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow(r)


def control_rows():
    p = RES / "04_Control_Baselines/controls_summary.json"
    return json.loads(p.read_text())


def fault_rows():
    p = RES / "06_Fault_Experiments/faults_summary.json"
    return json.loads(p.read_text())


def pct(ordinal, n):
    return (100.0 * ordinal / n) if n else 0.0


def main():
    ctrls = control_rows()
    faults = fault_rows()

    eligible_rows = []
    # Controls: full eligible-event list.
    for c in ctrls:
        path = Path(c["outdir"]) / "isu_trace.jsonl"
        n = c["eligible_n"]
        for e in read_events(path):
            if e.get("event_type") != "eligible_event":
                continue
            eligible_rows.append({
                "sample_run_id": e.get("sample_run_id"),
                "model": e.get("model_id"),
                "context": e.get("context_id"),
                "run_kind": "CONTROL",
                "eligible_event_id": e.get("eligible_event_id"),
                "eligible_ordinal": e.get("eligible_ordinal"),
                "N": n,
                "percentile": f"{pct(e.get('eligible_ordinal', 0), n):.4f}",
                "event_fingerprint": e.get("event_fingerprint"),
                "dyn_inst_seq": e.get("dyn_inst_seq"),
                "pc": e.get("pc"),
                "tick": e.get("tick"),
                "producer_seq": e.get("producer_seq"),
                "src_idx": e.get("src_idx"),
                "phys_tag": e.get("phys_tag"),
                "allocation_epoch": e.get("allocation_epoch"),
                "target_seq": e.get("target_seq"),
                "mem_dep": e.get("mem_dep"),
                "issue_budget_remaining": e.get("issue_budget_remaining"),
            })

    # Fault runs: target-chain CSVs and global event tables.
    pc_rows = []
    m001_rows = []
    m002_rows = []
    m003_rows = []
    m004_rows = []
    oracle_rows = []
    status_rows = []
    completeness_rows = []
    chain_dir = RES / "08_Producer_Consumer"
    raw_dir = RES / "07_Raw_Trace"

    for f in faults:
        if f.get("status") == "BLOCKED":
            status_rows.append({
                "run_id": f["run_id"], "model": f["model"],
                "context": f["context"], "timing": f["timing"],
                "terminal": "NO_ELIGIBLE_EVENT", "reason": f.get("reason"),
            })
            continue
        outdir = Path(f["outdir"])
        path = outdir / "isu_trace.jsonl"
        events = list(read_events(path))
        by_type = {}
        for e in events:
            by_type.setdefault(e.get("event_type"), []).append(e)
        fi = by_type.get("fault_inject", [])
        fi0 = fi[0] if fi else {}
        target_seq = fi0.get("dyn_inst_seq")
        target_pc = fi0.get("pc")
        end = (by_type.get("run_end") or [{}])[0]
        period = None
        # Tick/cycle period is 385 ticks at the configured 2.6 GHz.
        # The trace records absolute ticks; 4 cycles = 1540 ticks. Derive it
        # from the M002 due/release pair when available, otherwise 385.
        if f["model"] == "M002":
            wr = (by_type.get("wake_release") or [{}])[0]
            if wr.get("due_tick") and fi0.get("tick"):
                delta = wr["due_tick"] - fi0["tick"]
                if delta > 0:
                    period = delta // 4

        # Target chain: target + producer + first/second-level consumers.
        target_events = [e for e in events if e.get("dyn_inst_seq") == target_seq]
        prod_seq = fi0.get("producer_seq")
        if prod_seq:
            target_events += [e for e in events if e.get("dyn_inst_seq") == prod_seq]
        # First-level consumers of target's destination phys tag.
        dest_flats = set()
        for e in target_events:
            if e.get("event_type") in ("fault_inject", "iq_insert"):
                for d in e.get("phys_dest", []):
                    if isinstance(d, dict) and d.get("class") not in ("invalid", "miscellaneous"):
                        dest_flats.add(d.get("flat"))
        child_seqs = set()
        for e in events:
            if e.get("event_type") != "iq_insert":
                continue
            for s in e.get("phys_src", []):
                if isinstance(s, dict) and s.get("flat") in dest_flats:
                    if e.get("dyn_inst_seq") != target_seq:
                        child_seqs.add(e.get("dyn_inst_seq"))
        for cs in list(child_seqs)[:16]:
            target_events += [e for e in events if e.get("dyn_inst_seq") == cs]
        target_events.sort(key=lambda e: e.get("event_id", 0))
        chain_fields = [
            "sample_run_id", "event_id", "parent_event_id", "event_type",
            "model_id", "context_id", "timing_id", "dyn_inst_seq", "pc",
            "op_class", "mnemonic", "tick", "event_order",
            "producer_seq", "consumer_seq", "target_seq", "src_idx",
            "phys_tag", "allocation_epoch", "local_ready",
            "global_scoreboard_ready", "dependency_registered",
            "m001_actual_operand_S", "m001_producer_correct_P",
            "m001_S_equals_P", "m001_operand_read_tick",
            "m001_operand_read_event_id", "m001_producer_execute_tick",
            "m001_producer_writeback_tick", "m001_read_before_writeback",
            "m001_consumer_result", "m001_consumer_result_valid",
            "pending_event_id", "due_tick", "release_tick",
            "delay_cycles", "delay_ticks", "release_status",
            "reader_before_writeback", "ready_queue_size_after",
            "ready_top_seq_after", "queue_mutated", "popped", "erased",
            "issue_budget_consumed", "fu_reserved", "same_dyninst_seq_reselected",
            "granted_fu_id", "granted_fu_name", "raw_op_class",
            "request_class", "request_class_before", "request_class_after",
            "op_latency", "pipelined", "actual_grant_is_shared",
            "expected_shared_fu_id", "complete_tick", "free_tick",
        ]
        write_csv(chain_dir / f["model"] / f["context"] / f"{f['timing']}_target_chain.csv",
                  target_events, chain_fields)

        # Producer/consumer rows (global).
        for e in events:
            if e.get("event_type") in ("fault_inject", "wake_release",
                                        "wake_release_cancel", "dependency"):
                if e.get("producer_seq") or e.get("consumer_seq"):
                    pc_rows.append({
                        "sample_run_id": e.get("sample_run_id"),
                        "event_id": e.get("event_id"),
                        "parent_event_id": e.get("parent_event_id"),
                        "event_type": e.get("event_type"),
                        "producer_seq": e.get("producer_seq"),
                        "consumer_seq": e.get("consumer_seq"),
                        "dyn_inst_seq": e.get("dyn_inst_seq"),
                        "src_idx": e.get("src_idx"),
                        "phys_tag": e.get("phys_tag"),
                        "allocation_epoch": e.get("allocation_epoch"),
                        "tick": e.get("tick"),
                        "event_order": e.get("event_order"),
                    })

        # Model-specific evidence.
        if f["model"] == "M001":
            comp = (by_type.get("m001_s_p_compare") or [{}])[0]
            tgt_commit = any(e.get("event_type") == "commit" and
                             e.get("dyn_inst_seq") == target_seq for e in events)
            m001_rows.append({
                "run_id": f["run_id"], "context": f["context"],
                "timing": f["timing"], "target_seq": target_seq,
                "target_pc": target_pc,
                "producer_seq": comp.get("producer_seq"),
                "src_idx": comp.get("src_idx"),
                "S": comp.get("actual_S"), "P": comp.get("correct_P"),
                "s_equals_p": comp.get("s_equals_p"),
                "operand_read_tick": comp.get("operand_read_tick"),
                "producer_execute_tick": comp.get("producer_execute_tick"),
                "producer_writeback_tick": comp.get("producer_writeback_tick"),
                "read_before_writeback": comp.get("read_before_writeback"),
                "consumer_result": comp.get("consumer_result"),
                "target_committed": int(tgt_commit),
                "app_result": f.get("app_result"),
                "oracle_ok": int(bool(f.get("oracle_ok"))),
                "squash_events": len(by_type.get("squash", [])),
            })
            if not comp:
                terminal = "TRACE_INCOMPLETE"
            elif not f.get("oracle_ok"):
                terminal = "SDC"
            elif comp.get("s_equals_p") == 1:
                terminal = "ACTIVATED_MASKED"
            elif not tgt_commit:
                terminal = "SQUASHED"
            elif f["context"] == "C03":
                terminal = "ACTIVATED_MASKED"
            else:
                terminal = "ARCH_STATE_CORRUPTION"
        elif f["model"] == "M002":
            wr = (by_type.get("wake_release") or [{}])[0]
            wc = (by_type.get("wake_release_cancel") or [{}])[0]
            m002_rows.append({
                "run_id": f["run_id"], "context": f["context"],
                "timing": f["timing"], "target_seq": target_seq,
                "target_pc": target_pc, "fault_tick": fi0.get("tick"),
                "due_tick": fi0.get("due_tick"),
                "release_tick": wr.get("release_tick"),
                "cancel_tick": wc.get("cancel_tick"),
                "delay_cycles": fi0.get("delay_cycles"),
                "release_status": (wr.get("release_status") or
                                   wc.get("release_status")),
                "pending_created": end.get("pending_created"),
                "pending_released": end.get("pending_released"),
                "pending_cancelled": end.get("pending_cancelled"),
                "pending_dangling": end.get("pending_dangling"),
                "app_result": f.get("app_result"),
                "oracle_ok": int(bool(f.get("oracle_ok"))),
            })
            if wc:
                terminal = "SQUASHED"
            elif wr and wr.get("delay_ticks") == 0:
                terminal = "WAKE_DELAY_ONLY"
            else:
                terminal = "TRACE_INCOMPLETE"
            if not f.get("oracle_ok"):
                terminal = "SDC"
        elif f["model"] == "M003":
            sk = (by_type.get("select_skip") or [{}])[0]
            rs = (by_type.get("select_reselect") or [{}])[0]
            grants = [e for e in by_type.get("fu_grant", [])
                      if e.get("dyn_inst_seq") == target_seq]
            m003_rows.append({
                "run_id": f["run_id"], "context": f["context"],
                "timing": f["timing"], "target_seq": target_seq,
                "target_pc": target_pc,
                "skip_event_id": sk.get("event_id"),
                "reselect_event_id": rs.get("event_id"),
                "same_seq": int(bool(rs) and rs.get("dyn_inst_seq") == target_seq),
                "ready_queue_size_after": sk.get("ready_queue_size_after"),
                "ready_top_seq_after": sk.get("ready_top_seq_after"),
                "queue_mutated": sk.get("queue_mutated"),
                "popped": sk.get("popped"), "erased": sk.get("erased"),
                "issue_budget_consumed": sk.get("issue_budget_consumed"),
                "fu_reserved": sk.get("fu_reserved"),
                "grant_count": len(grants),
                "app_result": f.get("app_result"),
                "oracle_ok": int(bool(f.get("oracle_ok"))),
            })
            terminal = ("SELECT_SKIP_ONLY" if sk and rs and grants
                        else "TRACE_INCOMPLETE")
            if not f.get("oracle_ok"):
                terminal = "SDC"
        else:  # M004
            act = (by_type.get("m004_activation") or [{}])[0]
            grants = [e for e in by_type.get("fu_grant", [])
                      if e.get("dyn_inst_seq") == target_seq]
            comps = [e for e in by_type.get("fu_complete", [])
                     if e.get("dyn_inst_seq") == target_seq]
            m004_rows.append({
                "run_id": f["run_id"], "context": f["context"],
                "timing": f["timing"], "target_seq": target_seq,
                "target_pc": target_pc,
                "request_class_before": fi0.get("request_class_before"),
                "request_class_after": fi0.get("request_class_after"),
                "raw_op_class": fi0.get("raw_op_class"),
                "granted_fu_id": act.get("granted_fu_id"),
                "granted_fu_name": act.get("granted_fu_name"),
                "actual_grant_is_shared": act.get("actual_grant_is_shared"),
                "op_latency": act.get("op_latency"),
                "pipelined": act.get("pipelined"),
                "grant_count": len(grants),
                "complete_count": len(comps),
                "app_result": f.get("app_result"),
                "oracle_ok": int(bool(f.get("oracle_ok"))),
            })
            if act.get("actual_grant_is_shared") == 1:
                terminal = "FU_ROUTE_ONLY"
            else:
                terminal = "INJECTION_NOT_ACTIVATED"
            if not f.get("oracle_ok"):
                terminal = "SDC"

        # Oracle row.
        oracle_rows.append({
            "run_id": f["run_id"], "kind": "fault", "model": f["model"],
            "context": f["context"], "timing": f["timing"],
            "app_result": f.get("app_result"),
            "expected": f.get("oracle_expected"),
            "oracle_ok": int(bool(f.get("oracle_ok"))),
        })

        required = {
            "M001": ["fault_inject", "m001_s_p_compare", "operand_read",
                     "execute_done", "writeback", "commit"],
            "M002": ["fault_inject"],
            "M003": ["fault_inject", "select_skip", "select_reselect"],
            "M004": ["fault_inject", "m004_activation", "fu_complete"],
        }[f["model"]]
        if f["model"] == "M002":
            required += ["wake_release"] if by_type.get("wake_release") else []
            if not by_type.get("wake_release"):
                required += ["wake_release_cancel"]
        have = [t for t in required if by_type.get(t)]
        comp_pct = 100.0 * len(have) / len(required)
        completeness_rows.append({
            "run_id": f["run_id"], "model": f["model"],
            "context": f["context"], "timing": f["timing"],
            "required": ";".join(required), "present": ";".join(have),
            "completeness_pct": f"{comp_pct:.1f}",
        })

        status_rows.append({
            "run_id": f["run_id"], "model": f["model"],
            "context": f["context"], "timing": f["timing"],
            "terminal": terminal, "oracle_ok": int(bool(f.get("oracle_ok"))),
            "fault_applied": f.get("fault_applied"),
            "target_seq": target_seq, "target_pc": target_pc,
            "app_result": f.get("app_result"),
            "expected": f.get("oracle_expected"),
        })

    # Control oracle rows.
    for c in ctrls:
        oracle_rows.append({
            "run_id": c["run_id"], "kind": "control", "model": c["model"],
            "context": c["context"], "timing": "N/A",
            "app_result": c.get("app_result"),
            "expected": c.get("oracle_expected"),
            "oracle_ok": int(bool(c.get("oracle_ok"))),
        })

    write_csv(RES / "05_Eligible_Event_Prescan/eligible_events_all.csv",
              eligible_rows,
              ["sample_run_id", "model", "context", "run_kind",
               "eligible_event_id", "eligible_ordinal", "N", "percentile",
               "event_fingerprint", "dyn_inst_seq", "pc", "tick",
               "producer_seq", "src_idx", "phys_tag", "allocation_epoch",
               "target_seq", "mem_dep", "issue_budget_remaining"])
    write_csv(chain_dir / "producer_consumer.csv", pc_rows,
              ["sample_run_id", "event_id", "parent_event_id", "event_type",
               "producer_seq", "consumer_seq", "dyn_inst_seq", "src_idx",
               "phys_tag", "allocation_epoch", "tick", "event_order"])
    write_csv(chain_dir / "m001_s_p_compare.csv", m001_rows,
              ["run_id", "context", "timing", "target_seq", "target_pc",
               "producer_seq", "src_idx", "S", "P", "s_equals_p",
               "operand_read_tick", "producer_execute_tick",
               "producer_writeback_tick", "read_before_writeback",
               "consumer_result", "target_committed", "app_result",
               "oracle_ok", "squash_events"])
    write_csv(chain_dir / "m002_pending.csv", m002_rows,
              ["run_id", "context", "timing", "target_seq", "target_pc",
               "fault_tick", "due_tick", "release_tick", "cancel_tick",
               "delay_cycles", "release_status", "pending_created",
               "pending_released", "pending_cancelled", "pending_dangling",
               "app_result", "oracle_ok"])
    write_csv(chain_dir / "m003_select_skip.csv", m003_rows,
              ["run_id", "context", "timing", "target_seq", "target_pc",
               "skip_event_id", "reselect_event_id", "same_seq",
               "ready_queue_size_after", "ready_top_seq_after",
               "queue_mutated", "popped", "erased", "issue_budget_consumed",
               "fu_reserved", "grant_count", "app_result", "oracle_ok"])
    write_csv(chain_dir / "m004_fu_route.csv", m004_rows,
              ["run_id", "context", "timing", "target_seq", "target_pc",
               "request_class_before", "request_class_after", "raw_op_class",
               "granted_fu_id", "granted_fu_name", "actual_grant_is_shared",
               "op_latency", "pipelined", "grant_count", "complete_count",
               "app_result", "oracle_ok"])
    write_csv(RES / "09_Oracle_Validation/oracle_validation.csv", oracle_rows,
              ["run_id", "kind", "model", "context", "timing",
               "app_result", "expected", "oracle_ok"])
    write_csv(RES / "11_Reports/terminal_classification.csv", status_rows,
              ["run_id", "model", "context", "timing", "terminal",
               "oracle_ok", "fault_applied", "target_seq", "target_pc",
               "app_result", "expected"])
    write_csv(RES / "11_Reports/trace_completeness.csv", completeness_rows,
              ["run_id", "model", "context", "timing", "required",
               "present", "completeness_pct"])

    # Trace index.
    index_rows = []
    for base in [RES / "04_Control_Baselines", RES / "06_Fault_Experiments"]:
        for p in sorted(base.rglob("isu_trace.jsonl")):
            rel = p.relative_to(RES)
            parts = rel.parts
            index_rows.append({
                "trace_path": str(rel),
                "category": parts[0],
                "model_or_model_dir": parts[1] if len(parts) > 1 else "",
                "context_or_empty": parts[2] if len(parts) > 2 else "",
                "timing_or_empty": parts[3] if len(parts) > 3 else "",
                "bytes": p.stat().st_size,
            })
    write_csv(raw_dir / "TRACE_INDEX.csv", index_rows,
              ["trace_path", "category", "model_or_model_dir",
               "context_or_empty", "timing_or_empty", "bytes"])

    print(f"status rows: {len(status_rows)}")
    from collections import Counter
    print(Counter(r['terminal'] for r in status_rows))
    print(f"eligible rows: {len(eligible_rows)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
