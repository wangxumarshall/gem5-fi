"""Unified event normalization and telemetry assembly."""
from pathlib import Path


def _int(v):
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def normalize_event(unit, row, source_file):
    """Convert a raw trace record into the unified event schema."""
    base = {"unit": unit, "source_file": source_file,
            "source_line": row.get("_line")}
    if unit == "IEX":
        base.update(event_id=row.get("event_id"), kind=row.get("event"),
                    tick=row.get("tick"), seq=row.get("seq"),
                    pc=row.get("pc"))
        if row.get("event") == "inject":
            base.update(value_before=row.get("normal"),
                        value_after=row.get("faulty"),
                        detail={k: row.get(k) for k in
                                ("a", "b", "site", "eligible_ordinal",
                                 "applied", "carry32")})
        elif row.get("event") == "reg_write":
            base.update(arch_reg=row.get("arch"), phys_reg=row.get("phys"),
                        value_before=row.get("old"),
                        value_after=row.get("new"))
        elif row.get("event") in ("writeback", "commit", "inst_exec_end"):
            dests = row.get("dests") or []
            if dests:
                d = dests[0]
                base.update(arch_reg=d.get("arch"), phys_reg=d.get("phys"),
                            value_after=d.get("value"),
                            detail={"producer_seq": d.get("producer_seq")})
        elif row.get("event") == "inst_exec_begin":
            srcs = row.get("srcs") or []
            base.update(detail={"srcs": [
                {"arch": s.get("arch"), "phys": s.get("phys"),
                 "value": s.get("value"),
                 "producer_seq": s.get("producer_seq")} for s in srcs]})
    elif unit == "IDU":
        base.update(event_id=row.get("event_id"),
                    parent_event_id=row.get("parent_event_id"),
                    kind=row.get("type"), tick=row.get("tick"),
                    pc=row.get("pc"), seq=row.get("seq"))
        if row.get("type") == "inject":
            base.update(arch_reg=row.get("rd"),
                        detail={k: row.get(k) for k in
                                ("normal_leaf", "decoded_leaf",
                                 "actual_leaf", "num_src", "num_dst")})
        elif row.get("type") in ("eligible_retired", "retire",
                                 "consumer_retire", "rename_target"):
            base.update(arch_reg=row.get("dst0_arch"),
                        phys_reg=row.get("dst0_phys"),
                        value_after=row.get("dst0_value"))
            if row.get("type", "").startswith("consumer"):
                base.update(detail={"consumer_src_arch":
                                    row.get("consumer_src_arch"),
                                    "consumer_src_phys":
                                    row.get("consumer_src_phys"),
                                    "consumer_static":
                                    row.get("consumer_static")})
        elif row.get("type") == "consumer_rename":
            base.update(arch_reg=row.get("consumer_src_arch"),
                        phys_reg=row.get("consumer_src_phys"),
                        detail={"consumer_static": row.get("consumer_static")})
    elif unit == "mmu-final":
        base.update(event_id=row.get("event_id"),
                    parent_event_id=row.get("parent_event_id"),
                    kind=row.get("kind"), tick=row.get("tick"),
                    va=row.get("va"), pa=row.get("pa"),
                    seq=_int(row.get("dyn_inst_seq")),
                    fault_id=_int(row.get("fault_id")),
                    detail={k: row.get(k) for k in
                            ("result_corrupted", "result_consumed",
                             "outcome", "masked_reason",
                             "eligible_ordinal", "fault_model",
                             "field", "translation_id", "request_id")
                            if row.get(k) not in (None, "")})
    else:
        base.update(kind=row.get("event") or row.get("Event") or
                    row.get("EventType") or row.get("type") or
                    row.get("operation") or "record")
        if row.get("event_id", row.get("EventID")) is not None:
            base["event_id"] = row.get("event_id", row.get("EventID"))
        for k in ("tick", "Tick"):
            if k in row:
                base["tick"] = row.get(k)
                break
        for k in ("pc", "PC", "Pc"):
            if k in row:
                base["pc"] = row.get(k)
                break
    return base


def build_telemetry(case, snaps, chains, comparison, verdict, run_meta):
    """Assemble telemetry.json (sections 7.1-7.4)."""
    phases = {}
    for name, snap in snaps.items():
        chain = chains[name]
        phases[name] = {
            "run_id": run_meta.get("run_id"),
            "phase": name,
            "unit": snap["unit"],
            "model": snap["model"],
            "platform": snap["platform"],
            "inject_flag": snap["inject"],
            "injection": {
                "hit": snap["inject_count"] > 0,
                "actual_injection_count": snap["inject_count"],
                "injection": chain["facts"] if chain["facts"].get("injected")
                else None,
                "activated": chain["propagation"].get("activated", False),
                "telemetry_snapshot": {
                    "tick": chain["facts"].get("tick"),
                    "cycle": None,
                    "pc": chain["facts"].get("pc"),
                    "seq": chain["facts"].get("seq"),
                    "ordinal": chain["facts"].get("ordinal"),
                    "target_structure": chain["facts"].get("site"),
                    "fault_type": chain["facts"].get("fault_type"),
                    "before": chain["facts"].get("before"),
                    "after": chain["facts"].get("after"),
                    "bit_diff": chain["facts"].get("bit_diff"),
                } if chain["facts"].get("injected") else None,
            },
            "propagation": chain["propagation"],
            "program": {
                "normal_exit": snap["output"].get("normal_exit"),
                "exit_cause": snap["output"].get("exit_cause"),
                "exit_code": snap["output"].get("exit_code"),
                "stdout_value": snap["output"].get("stdout_value"),
                "stdout_hex": snap["output"].get("stdout_hex"),
                "terminal": snap["output"].get("terminal"),
                "alarm": snap["output"].get("alarm"),
                "simulator_anomalies": snap["anomalies"],
                "monitor_scope": ("程序退出码/终端输出与仿真日志异常扫描"
                                  if snap["unit"] == "mmu-final" else
                                  "程序 stdout/SYSCALL 输出与仿真日志异常扫描"),
            },
            "stats": snap["stats"],
            "evidence": {
                "run_dir": snap["run_dir"],
                "trace": snap["trace_path"],
                "log": snap["log_path"],
                "evidence_complete": snap["evidence_complete"],
                "issues": snap["issues"],
            },
        }
    return {
        "schema": "midterm-demo-telemetry-v1",
        "generated": run_meta.get("finished"),
        "case": {k: case.get(k) for k in
                 ("id", "title", "unit", "model", "workload",
                  "expected_kind", "notes")},
        "run_meta": run_meta,
        "phases": phases,
        "comparison": comparison,
        "verdict": verdict,
    }
