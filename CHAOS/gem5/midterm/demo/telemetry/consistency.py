"""Configuration / evidence consistency checks for a demo session.

Every check records name, expected, actual, source, ok.  Nothing here may
silently pass a contradiction between configuration and raw traces.
"""
import hashlib
import json
import re
from pathlib import Path

ENV_ENABLE_KEYS = ("IEX_FAULT_ENABLED", "IFU_FAULT_ENABLED", "FI_ENABLE",
                   "CACHEFI_MODE", "DISP_ROLE", "RFWB_MODE", "RNU_ROLE")
OBJ_ENABLE_KEYS = ("mutationEnabled", "faultEnabled", "mmuFaultEnable")
OBJ_DISABLE_KEYS = ("countOnly",)
SIM_ANOMALY_RE = re.compile(
    r"panic|fatal|Traceback|SimException|assertion failed|SIGSEGV|Aborted|"
    r"exited with code 1", re.IGNORECASE)


def _sha256(path):
    h = hashlib.sha256()
    try:
        with open(path, "rb") as fh:
            for chunk in iter(lambda: fh.read(1 << 20), b""):
                h.update(chunk)
    except OSError:
        return None
    return h.hexdigest()


def _to_int(v):
    if v is None:
        return None
    if isinstance(v, bool):
        return int(v)
    if isinstance(v, int):
        return v
    try:
        return int(str(v), 0)
    except (TypeError, ValueError):
        return None


def _check(name, expected, actual, source, ok=None):
    if ok is None:
        ok = expected == actual
    return {"name": name, "expected": expected, "actual": actual,
            "source": source, "ok": bool(ok)}


def _first_obj(snap):
    objs = (snap.get("selection") or {}).get("objects") or {}
    return next(iter(objs.values()), {})


def _event_model(unit, rows):
    out = set()
    for r in rows:
        m = r.get("model") or r.get("fault_model")
        if m and (r.get("event") == "inject" or r.get("type") == "inject"
                  or r.get("kind") == "mmu_fault_activate"):
            out.add(str(m))
    return sorted(out)


def _configured_ordinal(snap):
    sel = snap.get("selection") or {}
    env = sel.get("env") or {}
    obj = _first_obj(snap)
    for k in ("IEX_SELECT_ORDINAL", "SELECT_ORDINAL", "ORDINAL"):
        if k in env:
            return _to_int(env[k])
    for k in ("targetOrdinal", "mmuEligibleEventIndex", "eventsToSkip"):
        if k in obj:
            v = _to_int(obj[k])
            return v + 1 if k == "eventsToSkip" and v is not None else v
    return None


def _configured_target(snap):
    sel = snap.get("selection") or {}
    env = sel.get("env") or {}
    obj = _first_obj(snap)
    for k in ("IEX_TARGET_PC", "TARGET_PC", "PC1", "PC", "MARKER_PC"):
        if k in env:
            return _to_int(env[k])
    for k in ("targetPC", "targetPc", "targetBranchPC", "mmuTargetVa"):
        if k in obj:
            return _to_int(obj[k])
    return None


def _enable_state(snap, phase):
    """Return (enabled, contradictions) from selection env/objects."""
    sel = snap.get("selection") or {}
    inject = bool(sel.get("inject"))
    env = sel.get("env") or {}
    obj = _first_obj(snap)
    contradictions = []
    # env variables
    for k in ENV_ENABLE_KEYS:
        if k not in env:
            continue
        v = str(env[k])
        if k.endswith("_FAULT_ENABLED") or k == "FI_ENABLE":
            on = v in ("1", "true", "True")
        elif k == "CACHEFI_MODE":
            on = v == "fault"
        elif k.endswith("_ROLE"):
            on = v == "fault"
        elif k.endswith("_MODE"):
            on = v == "fault"
        else:
            continue
        if on != inject:
            contradictions.append({"field": "env." + k, "expected": inject,
                                   "actual": on, "source": "selection.env"})
    # SimObject parameters
    for k in OBJ_ENABLE_KEYS:
        if k in obj and bool(obj[k]) != inject:
            contradictions.append({"field": "objects." + k,
                                   "expected": inject,
                                   "actual": bool(obj[k]),
                                   "source": "selection.objects"})
    for k in OBJ_DISABLE_KEYS:
        if k in obj:
            on = not bool(obj[k])
            if on != inject:
                contradictions.append({"field": "objects." + k,
                                       "expected": not inject,
                                       "actual": bool(obj[k]),
                                       "source": "selection.objects"})
    # phase semantics
    if phase in ("baseline", "control") and inject:
        contradictions.append({"field": "selection.inject", "expected": False,
                               "actual": True, "source": "selection.json"})
    if phase.startswith("inject-") and not inject:
        contradictions.append({"field": "selection.inject", "expected": True,
                               "actual": False, "source": "selection.json"})
    return inject, contradictions


def _log_outdir(log_text):
    m = re.search(r"--outdir=(\S+)", log_text or "")
    return m.group(1) if m else None


def check_phase(case, phase, snap, chains):
    """Consistency checks for one phase.  Returns list of check dicts."""
    checks = []
    sel = snap.get("selection") or {}
    src = "%s/selection.json" % phase
    unit = case.get("unit")
    model = str(case.get("model"))
    # presence of key fields (B13)
    for key in ("unit", "inject", "model", "workload", "gem5"):
        checks.append(_check("selection.%s present" % key, True,
                             key in sel and sel.get(key) not in (None, ""),
                             src))
    if not sel:
        return checks + [_check("selection.json readable", True, False,
                                "%s/selection.json" % phase)]
    # phase / unit / injection switch (baseline may run with unit=off)
    if phase == "baseline" and sel.get("unit") == "off":
        checks.append(_check("phase %s unit" % phase,
                             ["off", unit], sel.get("unit"), src, ok=True))
        # unit=off baseline ignores model (simulator default); not a conflict
        checks.append(_check("phase %s model" % phase, ["off", model],
                             str(sel.get("model")), src, ok=True))
    else:
        checks.append(_check("phase %s unit" % phase, unit,
                             sel.get("unit"), src))
        checks.append(_check("phase %s model" % phase, model,
                             str(sel.get("model")), src))
    enabled, contradictions = _enable_state(snap, phase)
    checks.append(_check("phase %s injection switch consistent" % phase,
                         [], contradictions, src, ok=not contradictions))
    if phase in ("baseline", "control") and snap.get("inject_count", 0) > 0:
        checks.append(_check("phase %s no injection events" % phase, 0,
                             snap.get("inject_count"), "raw trace", ok=False))
    if phase in ("baseline", "control"):
        # baseline/control logs must be free of simulator anomalies even when
        # the baseline runs with unit=off (snapshot skips anomaly scan then).
        anoms = set(snap.get("anomalies") or [])
        for m in SIM_ANOMALY_RE.finditer(snap.get("log_text") or ""):
            anoms.add(m.group(0))
        anoms = sorted(anoms)
        checks.append(_check("phase %s simulator clean" % phase, [], anoms,
                             "gem5 log", ok=not anoms))
    # configured trace file must live inside the same phase directory
    env = sel.get("env") or {}
    obj = _first_obj(snap)
    cfg_trace = None
    for k in ("IEX_TRACE_FILE", "TRACE_FILE", "TRACE", "OUT"):
        if k in env:
            cfg_trace = env[k]
    if cfg_trace is None:
        cfg_trace = obj.get("traceFile")
    if cfg_trace and str(cfg_trace).startswith("/"):
        checks.append(_check("phase %s selection trace phase" % phase,
                             phase, Path(cfg_trace).parent.name,
                             "selection trace path",
                             ok=Path(cfg_trace).parent.name == phase))
    # configured target PC / ordinal vs actual inject events
    cfg_pc = _configured_target(snap)
    cfg_ord = _configured_ordinal(snap)
    if phase.startswith("inject-") and snap.get("inject_events"):
        ev = snap["inject_events"][0]
        if case.get("unit") == "IEX":
            act_pc = _to_int(ev.get("pc"))
            act_ord = _to_int(ev.get("eligible_ordinal"))
        elif case.get("unit") == "IDU":
            act_pc = _to_int(ev.get("pc"))
            act_ord = None
            par = next((r for r in snap["rows"] if r.get("event_id") ==
                        ev.get("parent_event_id") and
                        r.get("type") == "eligible"), {})
            act_ord = _to_int(par.get("ordinal"))
        elif case.get("unit") == "mmu-final":
            try:
                act_pc = int(str(ev.get("va")), 16)
            except (TypeError, ValueError):
                act_pc = None
            act_ord = _to_int(ev.get("eligible_ordinal"))
        else:
            act_pc = act_ord = None
        if cfg_pc is not None and act_pc is not None:
            checks.append(_check("phase %s target PC" % phase, act_pc, cfg_pc,
                                 src))
        if cfg_ord is not None and act_ord is not None:
            checks.append(_check("phase %s ordinal" % phase, act_ord, cfg_ord,
                                 src))
        # event model / unit provenance
        ev_models = _event_model(case.get("unit"), snap["rows"])
        if ev_models:
            exp_models = {model, "%s-%s" % (case.get("unit"), model)}
            if case.get("unit") == "mmu-final":
                exp_models = {model}
            bad = [m for m in ev_models if m not in exp_models]
            checks.append(_check("phase %s event model" % phase, [], bad,
                                 "raw trace", ok=not bad))
    # trace provenance: trace path must live inside the phase run_dir
    run_dir = str(Path(snap.get("run_dir") or "").resolve())
    tr = snap.get("trace_path")
    if tr:
        tpath = Path(tr).resolve()
        same_phase = tpath.parent.name == Path(run_dir).name
        inside = str(tpath).startswith(run_dir)
        checks.append(_check("phase %s trace provenance" % phase, True,
                             inside or same_phase, "trace path",
                             ok=inside or same_phase))
    # log outdir provenance
    log_out = _log_outdir(snap.get("log_text"))
    if log_out:
        lod = Path(log_out).resolve()
        rd = Path(run_dir)
        checks.append(_check("phase %s log outdir phase" % phase,
                             rd.name, lod.name, "gem5 log command line",
                             ok=lod.name == rd.name))
    # config.ini injector switch should mirror selection inject flag
    cfg_ini = Path(snap.get("run_dir") or "") / "config.ini"
    if cfg_ini.exists():
        txt = cfg_ini.read_text(errors="replace")
        for key in ("mutationEnabled", "faultEnabled", "mmuFaultEnable"):
            m = re.search(r"^%s=(true|false)$" % key, txt, re.M)
            if m:
                actual = m.group(1) == "true"
                checks.append(_check("phase %s config.ini %s" % (phase, key),
                                     bool(sel.get("inject")), actual,
                                     "config.ini"))
        if case.get("unit") == "mmu-final":
            m = re.search(r"^mmuFaultModel=(\S+)", txt, re.M)
            if m:
                checks.append(_check("phase %s config.ini fault model" %
                                     phase, model, m.group(1), "config.ini"))
    return checks


def _config_ini_norm(path):
    """Normalize config.ini so only comparable simulator structure remains."""
    out = []
    skip = False
    injector_blocks = ("midterm_injector", "midterm_mmu")
    for line in Path(path).read_text(errors="replace").splitlines():
        if line.startswith("["):
            skip = any(b in line for b in injector_blocks)
            if not skip:
                out.append(re.sub(r"^\[[^\]]+\]", "[NODE]", line))
            continue
        if skip:
            continue
        if "=" not in line:
            continue
        k, v = line.split("=", 1)
        if k == "children":
            toks = [t for t in v.split()
                    if "midterm_injector" not in t and "midterm_mmu" not in t]
            v = " ".join(sorted(toks))
        elif k in ("path", "name", "evtTraceFile", "traceFile", "cwd"):
            v = re.sub(r"midterm_(injector|mmu)", "INJECTOR", v)
            v = re.sub(r"\S*/[^ ]*", "PATH", v)
        elif v.startswith("/"):
            v = "PATH"
        out.append("%s=%s" % (k, v))
    return "\n".join(sorted(out))


def check_session(case, snaps, inject_phases, session_dir, run_meta):
    """Cross-phase consistency checks (workload / binary / config)."""
    checks = []
    phases = [p for p in ("baseline", "control") if p in snaps] + \
        list(inject_phases)
    # workload identity across phases
    workloads = {p: (snaps[p].get("selection") or {}).get("workload")
                 for p in phases}
    vals = set(str(v) for v in workloads.values())
    checks.append(_check("session workload path identical across phases",
                         True, vals if len(vals) <= 1 else sorted(vals),
                         "selection.json workload", ok=len(vals) <= 1))
    # gem5 binary identity across phases
    gem5s = {p: (snaps[p].get("selection") or {}).get("gem5")
             for p in phases}
    gvals = set(str(v) for v in gem5s.values())
    checks.append(_check("session gem5 path identical across phases", True,
                         gvals if len(gvals) <= 1 else sorted(gvals),
                         "selection.json gem5", ok=len(gvals) <= 1))
    # workload sha256 (if workspace binary exists)
    wpath = next((v for v in workloads.values() if v), None)
    wsha = _sha256(wpath) if wpath else None
    meta_wsha = run_meta.get("workload_sha256")
    if wsha and meta_wsha and str(meta_wsha) not in ("x", "test"):
        checks.append(_check("workload sha256 matches run meta", meta_wsha,
                             wsha, "workspace binary",
                             ok=str(meta_wsha) == wsha))
    # gem5 sha256
    gpath = next((v for v in gem5s.values() if v), None)
    gsha = _sha256(gpath) if gpath and Path(gpath).exists() else None
    meta_gsha = run_meta.get("gem5_sha256")
    if gsha and meta_gsha and meta_gsha not in ("x", "test"):
        checks.append(_check("gem5 sha256 matches run meta", meta_gsha, gsha,
                             "gem5 binary", ok=str(meta_gsha) == gsha))
    # platform identity across phases
    plats = {p: (snaps[p].get("selection") or {}).get("platform")
             for p in phases}
    pvals = set(str(v) for v in plats.values())
    checks.append(_check("session platform identical across phases", True,
                         sorted(pvals) if len(pvals) <= 1 else sorted(pvals),
                         "selection.json platform", ok=len(pvals) <= 1))
    # configured injection target must match between control and every inject
    # phase (baseline runs with unit=off and has no target configuration).
    targets = {p: _configured_target(snaps[p]) for p in phases
               if p != "baseline"}
    targets = {p: t for p, t in targets.items() if t is not None}
    if len(targets) >= 2:
        ref_p = next((p for p in inject_phases if p in targets),
                     next(iter(targets)))
        for p, t in targets.items():
            if p == ref_p:
                continue
            checks.append(_check("phase %s target config matches %s" %
                                 (p, ref_p), targets[ref_p], t,
                                 "selection.json target"))
    # config.ini comparable structure across phases (allowlisted diff)
    norm = {}
    for p in phases:
        cp = Path(snaps[p].get("run_dir") or "") / "config.ini"
        if cp.exists():
            norm[p] = _config_ini_norm(cp)
    if len(norm) >= 2:
        ref_p = "baseline" if "baseline" in norm else next(iter(norm))
        diffs = [p for p in norm if p != ref_p and norm[p] != norm[ref_p]]
        checks.append(_check("session config.ini comparable structure "
                             "identical", [], diffs, "config.ini",
                             ok=not diffs))
    # log provenance: each log references its own phase name and one session
    roots = {}
    for p in phases:
        log_out = _log_outdir(snaps[p].get("log_text"))
        rd = Path(snaps[p].get("run_dir") or "").resolve()
        if log_out:
            lod = Path(log_out).resolve()
            checks.append(_check("phase %s log belongs to phase dir" % p,
                                 rd.name, lod.name, "gem5 log",
                                 ok=lod.name == rd.name))
            roots[p] = str(lod.parent)
    if len(roots) >= 2:
        rvals = set(roots.values())
        checks.append(_check("log session root identical across phases", True,
                             sorted(rvals) if len(rvals) <= 1 else
                             sorted(rvals), "gem5 log",
                             ok=len(rvals) <= 1))
    # selection traceFile must share the same session root as the logs
    for p in phases:
        sel = snaps[p].get("selection") or {}
        tr_file = None
        env = sel.get("env") or {}
        obj = next(iter((sel.get("objects") or {}).values()), {})
        for k in ("IEX_TRACE_FILE", "TRACE_FILE", "TRACE", "OUT"):
            if k in env:
                tr_file = env[k]
        if tr_file is None:
            tr_file = obj.get("traceFile")
        if tr_file and roots.get(p):
            troot = str(Path(tr_file).resolve().parent.parent)
            checks.append(_check("phase %s trace session root" % p,
                                 roots[p], troot, "selection trace path",
                                 ok=troot == roots.get(p)))
    return checks


def merge_extra_checks(consistency, per_phase_extra, session_extra):
    """Merge phase-mapping audit checks and recompute conflicts/consistent.

    Existing checks are preserved; identical checks are not duplicated so a
    repeated analysis of the same directory stays idempotent.
    """
    def _key(c):
        return (c.get("name"), c.get("source"), str(c.get("expected")),
                str(c.get("actual")))

    phases = consistency.setdefault("phases", {})
    for ph, extra in (per_phase_extra or {}).items():
        if not extra:
            continue
        bucket = phases.setdefault(ph, [])
        seen = {_key(c) for c in bucket}
        for c in extra:
            rec = {k: c[k] for k in ("name", "expected", "actual", "source",
                                     "ok") if k in c}
            rec.setdefault("ok", False)
            if _key(rec) not in seen:
                bucket.append(rec)
                seen.add(_key(rec))
    if session_extra:
        session = consistency.setdefault("session_checks", [])
        seen = {_key(c) for c in session}
        for c in session_extra:
            rec = {k: c[k] for k in ("name", "expected", "actual", "source",
                                     "ok") if k in c}
            rec.setdefault("ok", False)
            if _key(rec) not in seen:
                session.append(rec)
                seen.add(_key(rec))
    conflicts = []
    for p, cs in (consistency.get("phases") or {}).items():
        for c in cs:
            if c.get("ok") is False:
                conflicts.append({"phase": p, **c})
    for c in consistency.get("session_checks") or []:
        if c.get("ok") is False:
            conflicts.append({"phase": "session", **c})
    consistency["conflicts"] = conflicts
    consistency["consistent"] = not conflicts
    return consistency


def consistency_report(case, snaps, chains, inject_phases, session_dir,
                       run_meta):
    per_phase = {}
    for p in [x for x in ("baseline", "control") if x in snaps] + \
            list(inject_phases):
        per_phase[p] = check_phase(case, p, snaps[p], chains)
    session = check_session(case, snaps, inject_phases, session_dir, run_meta)
    conflicts = []
    for p, cs in per_phase.items():
        for c in cs:
            if not c["ok"]:
                conflicts.append({"phase": p, **c})
    for c in session:
        if not c["ok"]:
            conflicts.append({"phase": "session", **c})
    return {
        "schema": "midterm-demo-config-consistency-v1",
        "case": case.get("id"),
        "unit": case.get("unit"), "model": case.get("model"),
        "phases": per_phase,
        "session_checks": session,
        "conflicts": conflicts,
        "consistent": not conflicts,
    }


EVIDENCE_FILES = ("selection.json", "config.json", "config.ini", "stats.txt",
                  "events.jsonl", "events.csv", "isu_trace.jsonl",
                  "rob_fault_events.csv", "lsq_fwd_injections.log",
                  "prop_evt.txt.gz", "system.terminal")


def build_evidence_manifest(session_dir, snaps, run_meta):
    """Write evidence_manifest.json with sha256 of every raw evidence file."""
    session_dir = Path(session_dir)
    phases = {}
    for phase, snap in snaps.items():
        run_dir = Path(snap.get("run_dir") or "")
        files = {}
        if run_dir.is_dir():
            for name in EVIDENCE_FILES:
                fp = run_dir / name
                if fp.exists() and fp.is_file():
                    files[name] = _sha256(fp)
        lp = Path(snap.get("log_path") or "")
        if lp.exists() and lp.is_file():
            files["log:" + lp.name] = _sha256(lp)
        phases[phase] = {"run_dir": str(run_dir), "files": files}
    manifest = {
        "schema": "midterm-demo-evidence-manifest-v1",
        "case": run_meta.get("case_id"), "run_id": run_meta.get("run_id"),
        "session_dir": str(session_dir), "phases": phases,
    }
    (session_dir / "evidence_manifest.json").write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False) + "\n")
    return manifest


def verify_evidence_manifest(session_dir):
    """Verify raw evidence against an existing manifest (never regenerates).

    Paths are remapped relative to the current session directory so a
    legitimate whole-session relocation still verifies, while any changed
    raw file fails against the recorded digest.
    """
    session_dir = Path(session_dir)
    sp = session_dir / "evidence_manifest.json"
    if not sp.exists():
        return {"schema": "midterm-demo-evidence-integrity-v1",
                "manifest_present": False, "status": "unavailable",
                "reasons": ["历史会话未生成原始证据清单；仅能验证当前可读证据"],
                "mismatches": [], "verified_files": 0}
    manifest = json.loads(sp.read_text())
    mismatches = []
    verified = 0
    relocated = False
    for phase, info in (manifest.get("phases") or {}).items():
        rec_dir = Path(info.get("run_dir") or "")
        expected_dir = session_dir / phase
        if str(rec_dir) == str(expected_dir):
            run_dir = rec_dir
        else:
            # always verify against the current session location so a
            # relocated session still validates, and a missing phase in the
            # current session cannot silently fall back to an old path.
            run_dir = expected_dir
            if expected_dir.exists():
                relocated = True
        for name, digest in (info.get("files") or {}).items():
            if name.startswith("log:"):
                fp = session_dir / "logs" / name[4:]
                if not fp.exists():
                    fp = run_dir.parent / "logs" / name[4:]
            else:
                fp = run_dir / name
            actual = _sha256(fp) if fp.exists() else None
            if actual != digest:
                mismatches.append({"phase": phase, "file": name,
                                   "expected_sha256": digest,
                                   "actual_sha256": actual})
            else:
                verified += 1
    return {"schema": "midterm-demo-evidence-integrity-v1",
            "manifest_present": True, "relocated": relocated,
            "status": "PASS" if not mismatches else "FAIL",
            "reasons": ([] if not mismatches else
                        ["原始证据文件与运行结束时清单不一致"]),
            "mismatches": mismatches, "verified_files": verified}
