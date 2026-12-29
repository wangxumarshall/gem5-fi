"""Analyze a demo session directory and write derived evidence artifacts."""
import csv
import json
import time
from pathlib import Path

from adapters import snapshot as take_snapshot, unit_chain
from classifier.verdict import classify
from classifier.per_run import classify_phase, aggregate_session
from .normalize import normalize_event, build_telemetry
from .comparison import build_comparison
from .consistency import (consistency_report, build_evidence_manifest,
                          verify_evidence_manifest)
from .numeric import numeric_verification, causality_checks


def _dump(path, obj):
    Path(path).write_text(json.dumps(obj, indent=2, ensure_ascii=False,
                                     default=str) + "\n")


def _snap_with_log(run_dir, log_path=None):
    return take_snapshot(run_dir, log_path)


def _reference_value(case, comparison):
    v = case.get("expected_value")
    if v is not None:
        return v
    return (comparison.get("reference") or {}).get("value")


def _evaluate(case, snaps, chains, comparison, inject_phases, session_dir,
              run_meta, planned):
    consistency = consistency_report(case, snaps, chains, inject_phases,
                                     session_dir, run_meta)
    integrity = verify_evidence_manifest(session_dir)
    ref = _reference_value(case, comparison)
    numeric = numeric_verification(case, snaps, chains, inject_phases, ref)
    causality = causality_checks(case, snaps, chains, numeric, inject_phases)
    per_runs = []
    for ph in inject_phases:
        per_runs.append(classify_phase(case, ph, snaps, chains, comparison,
                                       consistency, numeric, integrity, ref))
    session_verdict = aggregate_session(case, per_runs, inject_phases,
                                        planned, integrity, consistency,
                                        snaps=snaps, comparison=comparison)
    return consistency, integrity, numeric, causality, per_runs, \
        session_verdict


def _legacy_verdict(case, snaps, chains, comparison, inject_phases,
                    consistency, numeric, per_runs, session_verdict):
    """Compatibility verdict.json: session classification + per-run detail."""
    v = dict(session_verdict)
    v["classification"] = session_verdict["classification"]
    v["checks"] = dict(comparison.get("checks", {}))
    v["checks"]["config_consistent"] = consistency.get("consistent", False)
    v["checks"]["evidence_integrity"] = \
        (session_verdict.get("repeat_stats", {}).get("evidence_integrity")
         != "FAIL")
    v["per_run"] = per_runs
    v["repeat_stats"] = session_verdict.get("repeat_stats", {})
    v["numeric_consistent"] = {
        p: (numeric.get("phases", {}).get(p) or {}).get("consistent")
        for p in inject_phases}
    existing = {r["classification"] for r in per_runs}
    if len(existing) == 1 and per_runs:
        v["priority_rule"] = per_runs[0].get("priority_rule",
                                             v.get("priority_rule"))
    return v


def analyze_session(case, session_dir, dirs, run_meta):
    """dirs = {"baseline": p|None, "control": p|None, "inject": [p, ...]}."""
    session_dir = Path(session_dir)
    snaps, chains = {}, {}
    logs = run_meta.get("logs", {})
    for phase, p in (("baseline", dirs.get("baseline")),
                     ("control", dirs.get("control"))):
        if p is not None and Path(p).exists():
            snaps[phase] = _snap_with_log(p, logs.get(phase))
    inject_phases = []
    for i, p in enumerate(dirs.get("inject") or [], 1):
        if p is not None and Path(p).exists():
            phase = "inject-%d" % i
            snaps[phase] = _snap_with_log(p, logs.get(phase))
            inject_phases.append(phase)
    for phase, snap in snaps.items():
        chains[phase] = unit_chain(snap)
    # enrich MMU chain with the control-run (normal) physical address
    if case.get("unit") == "mmu-final" and "control" in snaps:
        ctrl_rows = snaps["control"]["rows"]
        for ph in inject_phases:
            facts = chains[ph]["facts"]
            va = facts.get("va")
            if not va:
                continue
            norm = [r for r in ctrl_rows
                    if r.get("kind") == "translation_result" and
                    r.get("va") == va and r.get("result_corrupted") != "1"]
            if norm:
                facts["pa_normal"] = norm[-1].get("pa")
    comparison = build_comparison(case, snaps, chains, inject_phases)
    if run_meta.get("write_manifest") and \
            not (session_dir / "evidence_manifest.json").exists():
        build_evidence_manifest(session_dir, snaps, run_meta)
    planned = (run_meta.get("planned_repeats") or case.get("repeats") or
               len(inject_phases) or 1)
    consistency, integrity, numeric, causality, per_runs, session_v = \
        _evaluate(case, snaps, chains, comparison, inject_phases, session_dir,
                  run_meta, planned)
    comparison["checks"]["config_consistent"] = consistency.get(
        "consistent", False)
    comparison["checks"]["evidence_integrity"] = \
        integrity.get("status") != "FAIL"
    verdict = _legacy_verdict(case, snaps, chains, comparison, inject_phases,
                              consistency, numeric, per_runs, session_v)

    # manifest.json
    manifest = {
        "schema": "midterm-demo-manifest-v1",
        "run_id": run_meta.get("run_id"),
        "case_id": case["id"],
        "title": case.get("title"),
        "unit": case.get("unit"),
        "model_id": case.get("model"),
        "workload": case.get("workload"),
        "session_dir": str(session_dir),
        "git_commit": run_meta.get("git_commit"),
        "gem5_sha256": run_meta.get("gem5_sha256"),
        "workload_sha256": run_meta.get("workload_sha256"),
        "commands": run_meta.get("commands"),
        "params": run_meta.get("params"),
        "seed": run_meta.get("seed"),
        "platform": case.get("platform"),
        "started": run_meta.get("started"),
        "finished": run_meta.get("finished"),
        "duration_seconds": run_meta.get("duration_seconds"),
        "phases": {
            ph: {
                "run_dir": s["run_dir"],
                "trace": s["trace_path"],
                "log": s["log_path"],
                "injection_count": s["inject_count"],
                "issues": s["issues"],
            } for ph, s in snaps.items()
        },
        "evidence_paths": [str(Path(s["run_dir"])) for s in snaps.values()],
        "per_run_verdicts": [
            {"phase": r["phase"], "classification": r["classification"]}
            for r in per_runs],
        "repeat_stats": session_v.get("repeat_stats"),
        "session_classification": session_v["classification"],
        "derived_files": ["manifest.json", "telemetry.json", "events.jsonl",
                          "propagation.json", "comparison.json",
                          "verdict.json", "summary.csv",
                          "session_verdict.json", "repeat_verdicts.json",
                          "repeat_results.csv", "config_consistency.json",
                          "evidence_integrity.json",
                          "numeric_verification.json",
                          "causality_checks.json",
                          "evidence_manifest.json"],
    }
    _dump(session_dir / "manifest.json", manifest)

    telemetry = build_telemetry(case, snaps, chains, comparison, verdict,
                                run_meta)
    _dump(session_dir / "telemetry.json", telemetry)
    _dump(session_dir / "propagation.json", {
        "schema": "midterm-demo-propagation-v1",
        "case": case["id"],
        "phases": {ph: {"steps": c["steps"], "facts": c["facts"],
                        "propagation": c["propagation"],
                        "unit": snaps[ph]["unit"]}
                   for ph, c in chains.items()},
    })
    _dump(session_dir / "comparison.json", comparison)
    _dump(session_dir / "verdict.json", verdict)
    _dump(session_dir / "session_verdict.json", session_v)
    _dump(session_dir / "repeat_verdicts.json", {
        "schema": "midterm-demo-repeat-verdicts-v1",
        "case": case["id"], "planned_repeats": planned,
        "executed_repeats": len(inject_phases),
        "session_classification": session_v["classification"],
        "repeat_stats": session_v["repeat_stats"],
        "runs": per_runs,
    })
    if run_meta.get("write_manifest"):
        integrity = verify_evidence_manifest(session_dir)
    _dump(session_dir / "config_consistency.json", consistency)
    _dump(session_dir / "evidence_integrity.json", integrity)
    _dump(session_dir / "numeric_verification.json", numeric)
    _dump(session_dir / "causality_checks.json", causality)
    write_repeat_csv(session_dir / "repeat_results.csv", case, per_runs,
                     numeric, session_v)

    # unified events.jsonl (all phases, with provenance)
    with (session_dir / "events.jsonl").open("w") as fh:
        for ph, snap in snaps.items():
            src = Path(snap["trace_path"]).name if snap["trace_path"] else ""
            for row in snap["rows"]:
                ev = normalize_event(snap["unit"], row, src)
                ev["phase"] = ph
                ev["case_id"] = case["id"]
                fh.write(json.dumps(ev, ensure_ascii=False, default=str) +
                         "\n")

    # summary.csv
    row = summarize_case(case, session_dir, snaps, comparison, verdict,
                         run_meta)
    write_summary_csv(session_dir / "summary.csv", [row])
    return row, manifest, telemetry, {p: chains[p] for p in chains}


def summarize_case(case, session_dir, snaps, comparison, verdict, run_meta):
    primary = verdict.get("primary_phase") or (
        "inject-1" if "inject-1" in snaps else None)
    snap = snaps.get(primary) if primary else None
    chain = unit_chain(snap) if snap else {"facts": {}, "propagation": {}}
    facts = chain.get("facts", {})
    prop = chain.get("propagation", {})
    checks = comparison.get("checks", {})
    inj_vals = [v["value"] for v in comparison.get("inject", [])]
    return {
        "case_id": case["id"], "unit": case.get("unit"),
        "model": case.get("model"), "workload": case.get("workload"),
        "verdict": verdict.get("classification"),
        "reference_value": comparison.get("reference", {}).get("value"),
        "baseline_value": (comparison.get("baseline") or {}).get("value"),
        "control_value": (comparison.get("control") or {}).get("value"),
        "inject_value": inj_vals[0] if inj_vals else None,
        "inject_values": ";".join(str(v) for v in inj_vals),
        "injection_count": snap["inject_count"] if snap else 0,
        "activated": prop.get("activated", False),
        "propagated": prop.get("propagated", False),
        "to_arch": prop.get("to_arch", False),
        "masked": prop.get("masked", False),
        "masked_reason": prop.get("masked_reason") or "",
        "normal_exit": (snap["output"].get("normal_exit") if snap else None),
        "alarm": (snap["output"].get("alarm") if snap else None),
        "simulator_clean": not (snap["anomalies"] if snap else []),
        "checks_ok": all(bool(v) for k, v in checks.items()
                         if isinstance(v, bool)),
        "planned_repeats": (verdict.get("repeat_stats") or {}).get(
            "planned_repeats"),
        "executed_repeats": (verdict.get("repeat_stats") or {}).get(
            "executed_repeats"),
        "sdc_count": (verdict.get("repeat_stats") or {}).get("sdc_count"),
        "valid_experiments": (verdict.get("repeat_stats") or {}).get(
            "valid_experiments"),
        "invalid_experiments": (verdict.get("repeat_stats") or {}).get(
            "invalid_experiments"),
        "sdc_ratio_planned": (verdict.get("repeat_stats") or {}).get(
            "sdc_ratio_planned"),
        "full_repeat_validation": (verdict.get("repeat_stats") or {}).get(
            "full_repeat_validation"),
        "numeric_consistent": (verdict.get("numeric_consistent") or {}).get(
            primary),
        "run_dir": str(session_dir),
        "timestamp": run_meta.get("finished"),
    }


SUMMARY_COLS = [
    "case_id", "unit", "model", "workload", "verdict", "reference_value",
    "baseline_value", "control_value", "inject_value", "inject_values",
    "injection_count", "activated", "propagated", "to_arch", "masked",
    "masked_reason", "normal_exit", "alarm", "simulator_clean", "checks_ok",
    "planned_repeats", "executed_repeats", "sdc_count", "valid_experiments",
    "invalid_experiments", "sdc_ratio_planned", "full_repeat_validation",
    "numeric_consistent", "run_dir", "timestamp",
]


def write_summary_csv(path, rows):
    with Path(path).open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=SUMMARY_COLS, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow(r)


REPEAT_COLS = ["case_id", "phase", "classification", "numeric_consistent",
               "evidence_level", "expected_faulty_output", "observed_output",
               "observed_path", "config_conflict_count", "reason"]


def write_repeat_csv(path, case, per_runs, numeric, session_v):
    with Path(path).open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=REPEAT_COLS)
        w.writeheader()
        for r in per_runs:
            ph = r.get("phase")
            num = (numeric.get("phases") or {}).get(ph, {})
            w.writerow({
                "case_id": case.get("id"), "phase": ph,
                "classification": r.get("classification"),
                "numeric_consistent": num.get("consistent"),
                "evidence_level": num.get("evidence_level"),
                "expected_faulty_output": num.get("expected_faulty_output"),
                "observed_output": num.get("observed_output"),
                "observed_path": num.get("observed_path"),
                "config_conflict_count": len(r.get("config_conflicts") or []),
                "reason": "; ".join(r.get("reasons") or []),
            })


def analyze_single(run_dir, out_dir=None):
    """Offline analysis of one existing real run (writes derived files only)."""
    run_dir = Path(run_dir)
    if out_dir is None:
        import paths
        out_dir = paths.RUNS_ROOT / "analysis" / run_dir.name
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    log = run_dir / "run.log"
    if not log.exists():
        sib = run_dir.parent / (run_dir.name + ".log")
        if not sib.exists():
            sib = run_dir.parent / "logs" / (run_dir.name + ".log")
        if sib.exists():
            log = sib
    snap = take_snapshot(run_dir, log if log.exists() else None)
    unit = snap["unit"]
    chain = unit_chain(snap)
    case = {"id": "analyze-%s" % unit, "title": "离线分析已有实验 %s" % run_dir,
            "unit": unit, "model": snap["model"],
            "workload": (snap["selection"] or {}).get("workload"),
            "platform": snap["platform"], "expected_kind": "unknown",
            "notes": "离线分析已有真实实验；缺少基线/对照时不会判为 SDC"}
    snaps = {"inject-1": snap}
    chains = {"inject-1": chain}
    comparison = build_comparison(case, snaps, chains, ["inject-1"])
    run_meta = {"run_id": "analyze-" + run_dir.name,
                "git_commit": None, "gem5_sha256": None,
                "workload_sha256": None, "started": None, "finished": None,
                "duration_seconds": None, "commands": None, "params": None,
                "seed": None, "logs": {}}
    consistency, integrity, numeric, causality, per_runs, session_v = \
        _evaluate(case, snaps, chains, comparison, ["inject-1"], out_dir,
                  run_meta, 1)
    comparison["checks"]["config_consistent"] = consistency.get(
        "consistent", False)
    verdict = _legacy_verdict(case, snaps, chains, comparison, ["inject-1"],
                              consistency, numeric, per_runs, session_v)
    telemetry = build_telemetry(case, snaps, chains, comparison, verdict,
                                run_meta)
    _dump(out_dir / "manifest.json", {
        "schema": "midterm-demo-manifest-v1", "case_id": case["id"],
        "source_run_dir": str(run_dir), "derived_dir": str(out_dir),
        "unit": unit, "model": snap["model"],
        "phases": {"inject-1": {"run_dir": snap["run_dir"],
                                "trace": snap["trace_path"],
                                "log": snap["log_path"],
                                "injection_count": snap["inject_count"],
                                "issues": snap["issues"]}},
    })
    _dump(out_dir / "telemetry.json", telemetry)
    _dump(out_dir / "propagation.json", {
        "schema": "midterm-demo-propagation-v1", "case": case["id"],
        "phases": {"inject-1": {"steps": chain["steps"],
                                "facts": chain["facts"],
                                "propagation": chain["propagation"],
                                "unit": unit}},
    })
    _dump(out_dir / "comparison.json", comparison)
    _dump(out_dir / "verdict.json", verdict)
    _dump(out_dir / "session_verdict.json", session_v)
    _dump(out_dir / "repeat_verdicts.json", {
        "schema": "midterm-demo-repeat-verdicts-v1", "case": case["id"],
        "planned_repeats": 1, "executed_repeats": 1,
        "session_classification": session_v["classification"],
        "repeat_stats": session_v["repeat_stats"], "runs": per_runs})
    _dump(out_dir / "config_consistency.json", consistency)
    _dump(out_dir / "evidence_integrity.json", integrity)
    _dump(out_dir / "numeric_verification.json", numeric)
    _dump(out_dir / "causality_checks.json", causality)
    write_repeat_csv(out_dir / "repeat_results.csv", case, per_runs, numeric,
                     session_v)
    with (out_dir / "events.jsonl").open("w") as fh:
        src = Path(snap["trace_path"]).name if snap["trace_path"] else ""
        for row in snap["rows"]:
            ev = normalize_event(unit, row, src)
            ev["phase"] = "inject-1"
            fh.write(json.dumps(ev, ensure_ascii=False, default=str) + "\n")
    row = summarize_case(case, out_dir, snaps, comparison, verdict, run_meta)
    write_summary_csv(out_dir / "summary.csv", [row])
    return row, out_dir
