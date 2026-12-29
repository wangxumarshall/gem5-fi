"""Rule-based SDC classifier with explicit priority and conflict handling.

Classification priority (highest first):
  1. SIMULATOR_ERROR  - gem5 panic/assert/traceback/abrupt simulator failure
  2. NOT_INJECTED     - no real injection event (or target not activated)
  3. CRASH / HANG     - simulated program/system abnormal termination
  4. DETECTED         - program/hardware detected and reported the error
  5. INCONCLUSIVE     - missing controls/output, baseline/control mismatch,
                        duplicate injection, evidence conflict
  6. SDC              - injected + propagated to arch + output differs +
                        normal exit + no alarm + clean simulator + controls ok
  7. MASKED           - injected, output correct, error masked/squashed/
                        retried/overwritten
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


def classify(case, snaps, chains, comparison, inject_phases):
    """Return verdict dict with classification, checks and reasons."""
    reasons = []
    primary = inject_phases[0] if inject_phases else None
    inj = snaps.get(primary)
    chain = chains.get(primary, {})
    prop = chain.get("propagation", {})
    facts = chain.get("facts", {})
    checks = comparison.get("checks", {})
    obs = _anon(inj) if inj else {}

    def result(kind, extra=None, rule=""):
        verdict = {"classification": kind, "reasons": reasons,
                   "priority_rule": rule, "checks": checks,
                   "primary_phase": primary}
        if extra:
            verdict.update(extra)
        return verdict

    if inj is None:
        reasons.append("缺少故障注入阶段运行结果")
        return result("INCONCLUSIVE", rule="missing inject run")

    # 1. simulator error
    anom = [a.lower() for a in obs["anomalies"]]
    if any(any(tok in a for tok in ERROR_TOKENS) for a in anom):
        reasons.append("gem5 日志出现模拟器异常关键字: %s" % ", ".join(anom))
        return result("SIMULATOR_ERROR", rule="simulator anomaly takes priority")

    # 2. injection / activation
    if obs["inject_count"] == 0:
        reasons.append("注入轨迹中未出现真实故障注入事件 (inject=0)")
        return result("NOT_INJECTED", rule="no real injection event")
    if obs["inject_count"] != 1:
        reasons.append("实际注入次数 %d != 1，存在意外重复注入" %
                       obs["inject_count"])
        return result("INCONCLUSIVE", rule="duplicate injection")
    if not prop.get("activated", False):
        reasons.append("已配置故障模型但未观察到激活事件")
        return result("NOT_INJECTED", rule="target not activated")

    if not checks.get("config_consistent", True):
        reasons.append("配置不一致：selection.json 的单元/模型/注入开关"
                       "与案例配置或基线/对照要求不符")
        return result("INCONCLUSIVE", rule="config mismatch")

    # 3. program/system termination
    cause = obs["exit_cause"]
    if obs["alarm"]:
        reasons.append("程序/系统在运行期间主动检测并报告: %s" % obs["alarm"])
        return result("DETECTED", rule="program/hardware detection")
    if not obs["normal_exit"]:
        if "limit reached" in cause.lower() or obs["exit_code"] == 124:
            reasons.append("仿真在预算内未正常推进: %s" % cause)
            return result("HANG", rule="simulation budget exhausted")
        reasons.append("被模拟程序未正常结束: cause=%r code=%r" %
                       (cause, obs["exit_code"]))
        return result("CRASH", rule="abnormal program termination")

    # 4. control experiments must be trustworthy
    if "baseline" not in snaps or not checks.get("baseline_matches_reference"):
        reasons.append("无故障基线与独立正确参考结果不一致或缺失")
        return result("INCONCLUSIVE", rule="baseline trust")
    if "control" not in snaps or not checks.get("control_matches_reference"):
        reasons.append("对照组结果与独立参考不一致或缺失")
        return result("INCONCLUSIVE", rule="control trust")
    if not checks.get("baseline_control_consistent"):
        reasons.append("无故障基线与对照组结果不一致")
        return result("INCONCLUSIVE", rule="baseline/control mismatch")
    if not checks.get("control_no_injection") or \
            not checks.get("baseline_no_injection"):
        reasons.append("基线或对照组发生了实际注入")
        return result("INCONCLUSIVE", rule="control unexpectedly injected")
    if not checks.get("control_evidence_complete", True):
        reasons.append("对照组原始轨迹缺失或损坏")
        return result("INCONCLUSIVE", rule="missing control trace")
    if not checks.get("inject_evidence_complete", True):
        reasons.append("注入组原始轨迹缺失或损坏")
        return result("INCONCLUSIVE", rule="missing inject trace")
    if not checks.get("baseline_evidence_complete", True):
        reasons.append("无故障基线证据缺失或损坏")
        return result("INCONCLUSIVE", rule="missing baseline evidence")

    if obs["value"] is None and inj["output"].get("normal_exit") is not True:
        reasons.append("无法获取最终程序输出")
        return result("INCONCLUSIVE", rule="missing final output")
    if comparison.get("output_changed", False) and obs["value"] is None \
            and obs["hex"] is None:
        reasons.append("输出比较显示存在差异，但注入组没有可用的最终输出值")
        return result("INCONCLUSIVE", rule="missing final output")

    # 5. SDC: output differs from independent reference
    differs = comparison.get("output_changed", False)
    ref = comparison.get("reference", {}).get("value")
    if differs:
        if prop.get("masked", False):
            reasons.append("最终输出与参考不同，但传播证据显示错误被掩盖 "
                           "(masked_reason=%r)，证据冲突" %
                           prop.get("masked_reason"))
            return result("INCONCLUSIVE", rule="conflict: masked evidence vs changed output")
        if not prop.get("to_output", False):
            reasons.append("输出不同但缺少最终输出事件证据")
            return result("INCONCLUSIVE", rule="missing output evidence")
        if not prop.get("propagated", False):
            reasons.append("输出不同但缺少可验证的传播链证据 "
                           "(仅注入/中间状态变化不足以判定 SDC)")
            return result("INCONCLUSIVE", rule="insufficient propagation evidence")
        if not all(checks.get("inject_result_differs", [])):
            reasons.append("重复运行中部分注入结果未产生差异")
            return result("INCONCLUSIVE", rule="inconsistent repeated results")
        missing = [st.get("title") for st in chain.get("steps", [])
                   if st.get("level") == "MISSING"]
        if missing:
            reasons.append("传播链存在缺失证据步骤: %s" % ", ".join(missing))
            return result("INCONCLUSIVE", rule="missing chain step evidence")
        reasons.append("独立参考结果 %s，基线与对照 %s 一致；"
                       "故障注入后输出为 %s，差异 %s" %
                       (ref, comparison.get("baseline", {}).get("value"),
                        obs["value"], comparison.get("delta", {})))
        reasons.append("故障已注入并激活，传播链验证通过，程序正常结束，"
                       "模拟器无异常，运行期间无检测报警")
        return result("SDC", rule="all SDC conditions satisfied")

    # 6. output correct -> masked / not injected
    if not prop.get("masked", False) and prop.get("to_arch", False):
        reasons.append("错误已进入架构状态但最终输出未变化（被后续计算抵消/覆盖）")
        return result("MASKED", rule="injected but final result unchanged")
    reasons.append("故障已注入但错误被 %s 掩盖，最终程序输出与参考一致 (%s)" %
                   (prop.get("masked_reason") or "overwrite/squash/retry",
                    obs["hex"] or obs["value"]))
    return result("MASKED", rule="injected and masked")
