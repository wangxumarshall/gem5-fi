"""Per-injection independent classification and session aggregation.

Every inject-N phase is classified on its own evidence (its own log, trace,
output, config checks and numeric verification).  The first run's verdict is
never reused for later runs.
"""
ERROR_TOKENS = ("panic", "fatal", "traceback", "simexception",
                "assertion failed", "sigsegv", "aborted")


def _anon(snap):
    out = snap["output"]
    return {
        "inject_count": snap["inject_count"],
        "normal_exit": out.get("normal_exit"),
        "exit_cause": out.get("exit_cause") or "",
        "exit_code": out.get("exit_code"),
        "alarm": out.get("alarm"),
        "anomalies": snap["anomalies"],
        "value": out.get("stdout_value"),
        "hex": out.get("stdout_hex"),
    }


def _failed(checks):
    return [c for c in (checks or []) if c.get("ok") is False]


def _shared_conflicts(consistency):
    """Baseline/control/session failures propagate to every dependent run."""
    phases = consistency.get("phases") or {}
    base = [dict(c, phase="baseline") for c in _failed(phases.get("baseline"))]
    ctrl = [dict(c, phase="control") for c in _failed(phases.get("control"))]
    sess = [dict(c, phase="session")
            for c in _failed(consistency.get("session_checks"))]
    return base, ctrl, sess


def shared_trust(snaps, comparison, consistency):
    """Shared baseline/control trust derived from checks + consistency."""
    base_c, ctrl_c, sess_c = _shared_conflicts(consistency)
    checks = (comparison or {}).get("checks", {})
    snaps = snaps or {}
    base_reasons, ctrl_reasons = [], []
    if "baseline" not in snaps:
        base_reasons.append("缺少无故障基线")
    else:
        if not checks.get("baseline_matches_reference"):
            base_reasons.append("无故障基线与独立正确参考结果不一致")
        if not checks.get("baseline_no_injection"):
            base_reasons.append("无故障基线发生了实际注入")
        if not checks.get("baseline_evidence_complete", True):
            base_reasons.append("无故障基线证据缺失或损坏")
        if (snaps.get("baseline") or {}).get("anomalies"):
            base_reasons.append("无故障基线出现模拟器异常: %s" % ", ".join(
                snaps["baseline"]["anomalies"]))
    if "control" not in snaps:
        ctrl_reasons.append("缺少对照组")
    else:
        if not checks.get("control_matches_reference"):
            ctrl_reasons.append("对照组结果与独立参考不一致")
        if not checks.get("control_no_injection"):
            ctrl_reasons.append("对照组发生了实际注入")
        if not checks.get("control_evidence_complete", True):
            ctrl_reasons.append("对照组原始轨迹缺失或损坏")
        if (snaps.get("control") or {}).get("anomalies"):
            ctrl_reasons.append("对照组出现模拟器异常: %s" % ", ".join(
                snaps["control"]["anomalies"]))
    if "baseline" in snaps and "control" in snaps and \
            not checks.get("baseline_control_consistent"):
        base_reasons.append("无故障基线与对照组结果不一致")
    for c in base_c:
        base_reasons.append("基线配置/证据冲突: %s expected=%r actual=%r" %
                            (c.get("name"), c.get("expected"),
                             c.get("actual")))
    for c in ctrl_c:
        ctrl_reasons.append("对照配置/证据冲突: %s expected=%r actual=%r" %
                            (c.get("name"), c.get("expected"),
                             c.get("actual")))
    shared_conflicts = base_c + ctrl_c + sess_c
    return {
        "baseline_trust": "PASS" if not base_reasons else "FAIL",
        "control_trust": "PASS" if not ctrl_reasons else "FAIL",
        "shared_config_consistency": ("PASS" if not shared_conflicts
                                      else "FAIL"),
        "config_consistency": (
            "PASS" if consistency.get("consistent", not shared_conflicts)
            else "FAIL"),
        "baseline_reasons": base_reasons,
        "control_reasons": ctrl_reasons,
        "conflicts": shared_conflicts,
    }


def _base_trust(snaps, comparison, consistency):
    shared = shared_trust(snaps, comparison, consistency)
    return shared["baseline_reasons"] + shared["control_reasons"]


def classify_phase(case, phase, snaps, chains, comparison, consistency,
                   numeric, integrity, ref_value):
    """Return a per-run verdict dict for one inject-N phase."""
    reasons = []
    snap = snaps.get(phase)
    if snap is None:
        return {"phase": phase, "classification": "INCONCLUSIVE",
                "priority_rule": "missing inject run",
                "reasons": ["缺少该注入阶段运行结果"],
                "checks": {}, "numeric_consistent": None,
                "config_conflicts": []}
    chain = chains.get(phase, {})
    prop = chain.get("propagation", {})
    checks = comparison.get("checks", {})
    obs = _anon(snap)
    num = (numeric.get("phases") or {}).get(phase, {})
    cons = consistency.get("phases", {}).get(phase, [])
    own_conflicts = [dict(c, phase=phase) for c in _failed(cons)]
    base_c, ctrl_c, session_conflicts = _shared_conflicts(consistency)
    shared_conflicts = base_c + ctrl_c + session_conflicts
    shared = shared_trust(snaps, comparison, consistency)
    phase_conflicts = own_conflicts + shared_conflicts
    integrity_fail = integrity.get("status") == "FAIL"

    def result(kind, rule, extra=None):
        v = {"phase": phase, "classification": kind, "reasons": reasons,
             "priority_rule": rule, "checks": checks,
             "config_conflicts": phase_conflicts,
             "baseline_trust": shared["baseline_trust"],
             "control_trust": shared["control_trust"],
             "numeric_consistent": num.get("consistent"),
             "evidence_level": num.get("evidence_level")}
        if extra:
            v.update(extra)
        return v

    anom = [a.lower() for a in obs["anomalies"]]
    if any(any(tok in a for tok in ERROR_TOKENS) for a in anom):
        reasons.append("gem5 日志出现模拟器异常关键字: %s" % ", ".join(anom))
        return result("SIMULATOR_ERROR", "simulator anomaly takes priority")

    if phase_conflicts:
        reasons.append("配置/运行归属一致性冲突: %s" %
                       "; ".join("%s.%s expected=%r actual=%r" %
                                 (c.get("phase", phase), c.get("name"),
                                  c.get("expected"), c.get("actual"))
                                 for c in phase_conflicts))
        return result("INCONCLUSIVE", "config/evidence consistency conflict")
    if integrity_fail:
        reasons.append("原始证据完整性校验失败: %s" %
                       ", ".join("%s/%s" % (m.get("phase"), m.get("file"))
                                 for m in integrity.get("mismatches", [])))
        return result("INCONCLUSIVE", "raw evidence integrity conflict")

    if obs["inject_count"] == 0:
        reasons.append("注入轨迹中未出现真实故障注入事件 (inject=0)")
        return result("NOT_INJECTED", "no real injection event")
    if obs["inject_count"] != 1:
        reasons.append("实际注入次数 %d != 1，存在意外重复注入" %
                       obs["inject_count"])
        return result("INCONCLUSIVE", "duplicate injection")
    if not prop.get("activated", False):
        reasons.append("已配置故障模型但未观察到激活事件")
        return result("NOT_INJECTED", "target not activated")

    if obs["alarm"]:
        reasons.append("程序/系统在运行期间主动检测并报告: %s" % obs["alarm"])
        return result("DETECTED", "program/hardware detection")

    cause = obs["exit_cause"]
    if not obs["normal_exit"]:
        if "limit reached" in cause.lower() or obs["exit_code"] == 124:
            reasons.append("仿真在预算内未正常推进: %s" % cause)
            return result("HANG", "simulation budget exhausted")
        reasons.append("被模拟程序未正常结束: cause=%r code=%r" %
                       (cause, obs["exit_code"]))
        return result("CRASH", "abnormal program termination")

    trust = _base_trust(snaps, comparison, consistency)
    if trust:
        reasons.extend(trust)
        return result("INCONCLUSIVE", "baseline/control trust")
    if not checks.get("inject_evidence_complete", True) or snap.get("issues"):
        reasons.append("注入组原始轨迹缺失或损坏: %s" %
                       "; ".join(snap.get("issues") or []))
        return result("INCONCLUSIVE", "missing inject trace")
    if obs["value"] is None and obs["hex"] is None and \
            not (prop.get("masked") or case.get("unit") == "IDU"):
        reasons.append("无法获取最终程序输出")
        return result("INCONCLUSIVE", "missing final output")

    base_val = (comparison.get("baseline") or {}).get("value")
    ref = ref_value if ref_value is not None else base_val
    if ref is not None:
        differs = obs["value"] != ref
    else:
        differs = (obs["value"] != base_val)

    if differs:
        if prop.get("masked", False):
            reasons.append("最终输出与参考不同，但传播证据显示错误被掩盖 "
                           "(masked_reason=%r)，证据冲突" %
                           prop.get("masked_reason"))
            return result("INCONCLUSIVE", "conflict: masked vs changed output")
        if not prop.get("to_output", False):
            reasons.append("输出不同但缺少最终输出事件证据")
            return result("INCONCLUSIVE", "missing output evidence")
        if not prop.get("propagated", False):
            reasons.append("输出不同但缺少可验证的传播链证据")
            return result("INCONCLUSIVE", "insufficient propagation evidence")
        missing = [st.get("title") for st in chain.get("steps", [])
                   if st.get("level") == "MISSING"]
        if missing:
            reasons.append("传播链存在缺失证据步骤: %s" % ", ".join(missing))
            return result("INCONCLUSIVE", "missing chain step evidence")
        if num.get("verifiable") is False:
            reasons.append("数值传播验证缺少必要证据: %s" %
                           "; ".join(num.get("missing_evidence", [])))
            return result("INCONCLUSIVE", "numeric verification unavailable")
        if num.get("consistent") is not True:
            reasons.append("数值传播一致性校验未通过: %s" %
                           "; ".join(num.get("conflicts") or
                                     num.get("missing_evidence") or
                                     ["原因未知"]))
            return result("INCONCLUSIVE", "numeric propagation conflict")
        if num.get("observed_path") != "fault":
            reasons.append("实际输出未对应故障传播路径 (path=%r)" %
                           num.get("observed_path"))
            return result("INCONCLUSIVE", "numeric path conflict")
        reasons.append("独立参考结果 %s，基线/对照一致；故障注入后输出为 %s"
                       % (ref, obs["value"]))
        reasons.append("单次完整验收: 注入+激活+传播链+数值传播一致+正常结束+"
                       "无报警+模拟器无异常")
        return result("SDC", "all SDC conditions satisfied")

    if prop.get("masked", False) or prop.get("to_arch", False):
        reasons.append("故障已注入但错误被 %s 掩盖，最终程序输出与参考一致 "
                       "(%s)" % (prop.get("masked_reason") or
                                 "overwrite/squash/retry",
                                 obs["hex"] or obs["value"]))
        if num.get("verifiable") and num.get("consistent") is not True:
            reasons.append("数值传播验证与正常输出存在冲突: %s" %
                           "; ".join(num.get("conflicts") or []))
            return result("INCONCLUSIVE", "numeric masked conflict")
        return result("MASKED", "injected and masked")
    reasons.append("故障已注入但未观察到可验证的掩盖/传播证据")
    return result("INCONCLUSIVE", "unverified masked path")


VALID_CLASSES = ("SDC", "MASKED", "DETECTED")


def aggregate_session(case, per_runs, executed_phases, planned,
                      integrity, consistency, snaps=None, comparison=None):
    """Aggregate per-run verdicts into session verdict + reproduction rates."""
    planned = int(planned or len(executed_phases) or 1)
    n_exec = len(executed_phases)
    runs = list(per_runs)
    for i in range(n_exec + 1, planned + 1):
        runs.append({"phase": "inject-%d" % i,
                     "classification": "INCONCLUSIVE",
                     "priority_rule": "planned repeat missing",
                     "reasons": ["计划重复次数为 %d，但缺少 inject-%d 目录/阶段"
                                 % (planned, i)],
                     "config_conflicts": [], "numeric_consistent": None,
                     "evidence_level": None})
    classes = [r["classification"] for r in runs]
    reasons = []
    base_c, ctrl_c, session_conflicts = _shared_conflicts(consistency)
    shared_conflicts = base_c + ctrl_c + session_conflicts
    if snaps is not None:
        shared = shared_trust(snaps, comparison or {}, consistency)
    else:
        shared = {
            "baseline_trust": "PASS" if not base_c else "FAIL",
            "control_trust": "PASS" if not ctrl_c else "FAIL",
            "shared_config_consistency": ("PASS" if not shared_conflicts
                                          else "FAIL"),
            "config_consistency": (
                "PASS" if consistency.get("consistent",
                                          not shared_conflicts) else "FAIL"),
            "baseline_reasons": [], "control_reasons": [],
            "conflicts": shared_conflicts,
        }
    config_failed = shared["config_consistency"] == "FAIL"
    integrity_fail = integrity.get("status") == "FAIL"
    if integrity_fail:
        reasons.append("原始证据完整性校验失败")
    if integrity.get("manifest_present") is False:
        reasons.append("历史会话无运行结束证据清单（可验证范围受限）")
    for label, cs in (("Baseline", base_c), ("Control", ctrl_c),
                      ("Session", session_conflicts)):
        if cs:
            reasons.append("%s阶段配置一致性冲突: %s" %
                           (label, "; ".join(
                               "%s expected=%r actual=%r" %
                               (c.get("name"), c.get("expected"),
                                c.get("actual")) for c in cs)))
    complete = n_exec == planned
    if not complete:
        reasons.append("计划重复次数 %d 与实际执行次数 %d 不一致" %
                       (planned, n_exec))
    mixed = len(set(classes)) > 1
    if mixed:
        reasons.append("各次重复运行分类不一致: %s" %
                       ", ".join("%s=%s" % (r["phase"], r["classification"])
                                 for r in runs))
    kind = None
    if not shared_conflicts and not config_failed and not integrity_fail \
            and complete and not mixed:
        kind = classes[0]
        reasons.append("全部 %d 次重复运行独立验收均为 %s" % (planned, kind))
    else:
        kind = "INCONCLUSIVE"
        if not reasons:
            reasons.append("重复运行未能全部通过完整独立验收")
    sdc_n = sum(1 for c in classes if c == "SDC")
    masked_n = sum(1 for c in classes if c == "MASKED")
    detected_n = sum(1 for c in classes if c == "DETECTED")
    valid_n = sum(1 for c in classes if c in VALID_CLASSES)
    invalid_n = len(classes) - valid_n
    full = (complete and not mixed and not shared_conflicts and
            not config_failed and not integrity_fail and
            kind in VALID_CLASSES)
    stats = {
        "planned_repeats": planned,
        "executed_repeats": n_exec,
        "total_records": len(runs),
        "valid_experiments": valid_n,
        "invalid_experiments": invalid_n,
        "sdc_count": sdc_n,
        "masked_count": masked_n,
        "detected_count": detected_n,
        "simulator_error_count": classes.count("SIMULATOR_ERROR"),
        "inconclusive_count": classes.count("INCONCLUSIVE"),
        "not_injected_count": classes.count("NOT_INJECTED"),
        "crash_count": classes.count("CRASH"),
        "hang_count": classes.count("HANG"),
        "sdc_ratio_planned": "%.0f/%d" % (sdc_n, planned),
        "sdc_to_planned": (sdc_n / planned if planned else None),
        "sdc_to_valid": (sdc_n / valid_n if valid_n else None),
        "complete_repeats": complete,
        "all_repeats_valid": invalid_n == 0 and complete,
        "full_repeat_validation": "PASS" if full else "FAIL",
        "evidence_integrity": integrity.get("status"),
        "baseline_trust": shared["baseline_trust"],
        "control_trust": shared["control_trust"],
        "config_consistency": shared["config_consistency"],
    }
    return {
        "schema": "midterm-demo-session-verdict-v1",
        "case": case.get("id"), "unit": case.get("unit"),
        "model": case.get("model"), "classification": kind,
        "primary_phase": "inject-1" if runs else None,
        "priority_rule": ("all repeated injections independently verified"
                          if full else "session aggregation / conflict"),
        "reasons": reasons, "repeat_stats": stats, "shared": shared,
    }
