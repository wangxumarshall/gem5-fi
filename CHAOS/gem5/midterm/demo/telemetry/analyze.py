"""Analyze a demo session directory and write derived evidence artifacts."""
import csv
import json
import re
import time
from pathlib import Path

from adapters import snapshot as take_snapshot, unit_chain
from classifier.verdict import classify
from classifier.per_run import (classify_phase, aggregate_session,
                                shared_trust)
from .normalize import normalize_event, build_telemetry
from .comparison import build_comparison
from .consistency import (consistency_report, build_evidence_manifest,
                          verify_evidence_manifest, merge_extra_checks)
from .numeric import numeric_verification, causality_checks

INJECT_PHASE_RE = re.compile(r"^inject-(\d+)$")


def _dump(path, obj):
    Path(path).write_text(json.dumps(obj, indent=2, ensure_ascii=False,
                                     default=str) + "\n")


def _snap_with_log(run_dir, log_path=None):
    return take_snapshot(run_dir, log_path)


def parse_inject_phase(name):
    """Parse a real inject-N phase name; reject non-canonical/illegal names."""
    m = INJECT_PHASE_RE.match(str(name or ""))
    if not m:
        return None
    digits = m.group(1)
    idx = int(digits)
    if idx < 1 or str(idx) != digits:
        return None
    return idx


def _started_repeats(run_meta):
    """Real number of started inject runs when raw evidence records it."""
    if isinstance(run_meta.get("started_repeats"), int):
        return run_meta["started_repeats"]
    cmds = run_meta.get("commands")
    if isinstance(cmds, list) and cmds:
        n = sum(1 for c in cmds if isinstance(c, dict) and
                str(c.get("phase", "")).startswith("inject-"))
        if n:
            return n
    return "UNKNOWN"


def _collect_inject_entries(raw_injects, session_dir, run_meta):
    """Map real inject-N directories to phases by parsed directory identity.

    Returns (entries sorted by real numeric id, illegal_entries,
    duplicate_entries, mapping_conflicts).  List position is never used as a
    phase identifier.
    """
    entries, illegal, duplicates, conflicts = [], [], [], []
    for item in raw_injects or []:
        explicit_phase = None
        if isinstance(item, dict):
            explicit_phase = item.get("phase")
            path = item.get("path") or item.get("run_dir")
        elif isinstance(item, (tuple, list)) and len(item) == 2:
            explicit_phase, path = item
        else:
            path = item
        if path is None:
            illegal.append({"entry": str(item), "reason": "missing path"})
            continue
        p = Path(path)
        base_idx = parse_inject_phase(p.name)
        if base_idx is None:
            illegal.append({
                "entry": p.name,
                "reason": "unrecognized inject phase directory name"})
            continue
        base_phase = "inject-%d" % base_idx
        decl_phase = None
        if explicit_phase is not None:
            d_idx = parse_inject_phase(explicit_phase)
            if d_idx is None:
                illegal.append({
                    "entry": str(item),
                    "reason": "invalid explicit phase %r" % explicit_phase})
                continue
            decl_phase = "inject-%d" % d_idx
        if decl_phase is not None and decl_phase != base_phase:
            # The real directory name is the ground truth phase identity.
            conflicts.append({
                "phase": base_phase, "name": "phase directory identity",
                "expected": base_phase, "actual": decl_phase,
                "source": "explicit phase mapping", "ok": False})
        entries.append({"phase": base_phase, "index": base_idx, "path": p})
    # dedupe by real phase identity; first occurrence wins
    seen, unique = {}, []
    for e in entries:
        if e["phase"] in seen:
            duplicates.append({"phase": e["phase"],
                               "kept": str(seen[e["phase"]]["path"]),
                               "duplicate": str(e["path"])})
        else:
            seen[e["phase"]] = e
            unique.append(e)
    unique.sort(key=lambda e: e["index"])
    # cross-check explicit phase map (phase -> directory) if supplied
    for ph, declared in (run_meta.get("phase_map") or {}).items():
        d = Path(str(declared))
        if d.name != ph:
            conflicts.append({
                "phase": ph, "name": "phase map directory",
                "expected": ph, "actual": d.name,
                "source": "run_meta.phase_map", "ok": False})
    # cross-check recorded manifest phase -> run_dir identity
    for fn in ("manifest.json", "evidence_manifest.json"):
        fp = Path(session_dir) / fn
        if not fp.exists():
            continue
        try:
            data = json.loads(fp.read_text())
        except (OSError, ValueError):
            continue
        for ph, info in (data.get("phases") or {}).items():
            if not str(ph).startswith("inject-"):
                continue
            if parse_inject_phase(ph) is None:
                conflicts.append({
                    "phase": str(ph), "name": "manifest phase identifier",
                    "expected": "inject-N", "actual": str(ph),
                    "source": fn, "ok": False})
                continue
            rec = info.get("run_dir") if isinstance(info, dict) else info
            if rec:
                rbase = Path(str(rec)).name
                if rbase != ph:
                    conflicts.append({
                        "phase": ph, "name": "manifest phase mapping",
                        "expected": ph, "actual": rbase,
                        "source": fn, "ok": False})
    return unique, illegal, duplicates, conflicts


def _audit_checks(audit):
    """Turn phase-mapping audit facts into consistency check records.

    Mapping conflicts and missing/orphan logs are phase-local checks so they
    reject only the affected real phase; malformed/duplicate entries are
    session-level structural failures.
    """
    per_phase, session_audit = {}, []
    for c in audit.get("mapping_conflicts") or []:
        rec = {k: c[k] for k in ("name", "expected", "actual", "source",
                                 "ok") if k in c}
        rec.setdefault("ok", False)
        per_phase.setdefault(c.get("phase") or "session", []).append(rec)
    for m in audit.get("missing_logs") or []:
        per_phase.setdefault(m["phase"], []).append({
            "name": "phase %s log present" % m["phase"],
            "expected": True, "actual": False,
            "source": m.get("log") or "gem5 log", "ok": False})
    for o in audit.get("orphan_logs") or []:
        per_phase.setdefault(o["phase"], []).append({
            "name": "phase %s orphan log without run directory" % o["phase"],
            "expected": False, "actual": True,
            "source": o.get("log") or "gem5 log", "ok": False})
    if audit.get("illegal_entries"):
        session_audit.append({
            "name": "inject phase directory names valid",
            "expected": [], "actual": audit["illegal_entries"],
            "source": "session dirs", "ok": False})
    if audit.get("duplicate_entries"):
        session_audit.append({
            "name": "inject phase identifiers unique",
            "expected": [], "actual": audit["duplicate_entries"],
            "source": "session dirs", "ok": False})
    return per_phase, session_audit


def _reference_value(case, comparison):
    v = case.get("expected_value")
    if v is not None:
        return v
    return (comparison.get("reference") or {}).get("value")


def _evaluate(case, snaps, chains, comparison, inject_phases, session_dir,
              run_meta, planned, audit=None, started_repeats="UNKNOWN"):
    consistency = consistency_report(case, snaps, chains, inject_phases,
                                     session_dir, run_meta)
    if audit:
        per_extra, sess_extra = _audit_checks(audit)
        consistency = merge_extra_checks(consistency, per_extra, sess_extra)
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
                                        snaps=snaps, comparison=comparison,
                                        audit=audit,
                                        started_repeats=started_repeats)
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
    entries, illegal, duplicates, mapping_conflicts = \
        _collect_inject_entries(dirs.get("inject"), session_dir, run_meta)
    inject_phases = []
    missing_logs = []
    for e in entries:
        phase = e["phase"]
        p = e["path"]
        if not Path(p).exists():
            illegal.append({"entry": str(p),
                            "reason": "inject directory does not exist"})
            continue
        log_path = logs.get(phase)
        if log_path is None:
            cand = session_dir / "logs" / (phase + ".log")
            log_path = str(cand) if cand.exists() else None
        if log_path is None or not Path(log_path).exists():
            missing_logs.append({"phase": phase, "log": log_path})
        snaps[phase] = _snap_with_log(p, log_path)
        inject_phases.append(phase)
    # inject log files present on disk without a matching run directory
    orphan_logs = []
    log_dir = session_dir / "logs"
    if log_dir.is_dir():
        present = set(inject_phases)
        for lp in sorted(log_dir.iterdir()):
            if not lp.is_file():
                continue
            idx = parse_inject_phase(lp.stem)
            if idx is None:
                continue
            ph = "inject-%d" % idx
            if ph not in present:
                orphan_logs.append({"phase": ph, "log": str(lp)})
    audit = {"illegal_entries": illegal, "duplicate_entries": duplicates,
             "mapping_conflicts": mapping_conflicts,
             "missing_logs": missing_logs, "orphan_logs": orphan_logs}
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
                  run_meta, planned, audit=audit,
                  started_repeats=_started_repeats(run_meta))
    all_runs = session_v.get("runs") or per_runs
    comparison["checks"]["config_consistent"] = consistency.get(
        "consistent", False)
    comparison["checks"]["evidence_integrity"] = \
        integrity.get("status") != "FAIL"
    verdict = _legacy_verdict(case, snaps, chains, comparison, inject_phases,
                              consistency, numeric, all_runs, session_v)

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
            for r in all_runs],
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
        "phase_mapping": session_v.get("phase_mapping"),
        "session_classification": session_v["classification"],
        "repeat_stats": session_v["repeat_stats"],
        "runs": all_runs,
    })
    if run_meta.get("write_manifest"):
        integrity = verify_evidence_manifest(session_dir)
    _dump(session_dir / "config_consistency.json", consistency)
    _dump(session_dir / "evidence_integrity.json", integrity)
    _dump(session_dir / "numeric_verification.json", numeric)
    _dump(session_dir / "causality_checks.json", causality)
    write_repeat_csv(session_dir / "repeat_results.csv", case, all_runs,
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
        "started_repeats": (verdict.get("repeat_stats") or {}).get(
            "started_repeats"),
        "executed_repeats": (verdict.get("repeat_stats") or {}).get(
            "executed_repeats"),
        "completed_repeats": (verdict.get("repeat_stats") or {}).get(
            "completed_repeats"),
        "missing_repeats": (verdict.get("repeat_stats") or {}).get(
            "missing_repeats"),
        "extra_repeats": (verdict.get("repeat_stats") or {}).get(
            "extra_repeats"),
        "baseline_trust": (verdict.get("repeat_stats") or {}).get(
            "baseline_trust"),
        "control_trust": (verdict.get("repeat_stats") or {}).get(
            "control_trust"),
        "config_consistency": (verdict.get("repeat_stats") or {}).get(
            "config_consistency"),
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
    "planned_repeats", "started_repeats", "executed_repeats",
    "completed_repeats", "missing_repeats", "extra_repeats",
    "baseline_trust", "control_trust", "config_consistency",
    "sdc_count", "valid_experiments",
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
