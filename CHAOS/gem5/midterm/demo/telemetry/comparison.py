"""Compare baseline, control and injection program results."""
from pathlib import Path


def _obs(snap):
    out = snap["output"]
    return {
        "value": out.get("stdout_value"),
        "hex": out.get("stdout_hex"),
        "normal_exit": out.get("normal_exit"),
        "exit_cause": out.get("exit_cause"),
        "exit_code": out.get("exit_code"),
        "alarm": out.get("alarm"),
        "anomalies": snap["anomalies"],
        "injection_count": snap["inject_count"],
        "terminal": out.get("terminal"),
        "source": out.get("source"),
        "normal_completion": bool(out.get("normal_exit")),
    }


def snap_issues_ok(snap):
    return snap is None or not snap.get("issues")


def _diff(a, b):
    if isinstance(a, int) and isinstance(b, int):
        return b - a
    return None


def build_comparison(case, snaps, chains, inject_phases):
    """Return comparison.json content (host reference vs baseline/control/inject)."""
    ref = case.get("expected_value")
    ref_desc = case.get("reference_desc", "宿主机独立参考实现")
    obs = {name: _obs(s) for name, s in snaps.items()}
    base = obs.get("baseline")
    ctrl = obs.get("control")
    inj_list = [(p, obs.get(p)) for p in inject_phases if p in obs]

    def matches(o):
        if o is None:
            return False
        if ref is not None:
            return o["value"] == ref and o["normal_completion"] is True
        # no numeric output: require normal completion
        return o["normal_completion"] is True

    checks = {}
    checks["baseline_matches_reference"] = matches(base)
    checks["control_matches_reference"] = matches(ctrl)
    checks["baseline_control_consistent"] = bool(
        base and ctrl and base["value"] == ctrl["value"] and
        base["normal_completion"] == ctrl["normal_completion"])
    checks["control_no_injection"] = bool(
        ctrl is not None and ctrl["injection_count"] == 0)
    checks["baseline_no_injection"] = bool(
        base is not None and base["injection_count"] == 0)
    checks["inject_result_differs"] = [
        (inj["value"] != ref if ref is not None
         else inj["value"] != (base or {}).get("value"))
        for _, inj in inj_list]
    checks["all_inject_normal_exit"] = all(
        inj["normal_completion"] for _, inj in inj_list)
    checks["all_inject_no_alarm"] = all(
        not inj["alarm"] for _, inj in inj_list)
    checks["all_inject_simulator_clean"] = all(
        not inj["anomalies"] for _, inj in inj_list)
    checks["all_inject_single_shot"] = all(
        inj["injection_count"] == 1 for _, inj in inj_list)

    def has_trace(s):
        return bool(s and s["rows"] and not s["issues"])
    ctrl_snap = snaps.get("control")
    checks["control_evidence_complete"] = bool(
        ctrl_snap is not None and
        (ctrl_snap["unit"] == "off" or has_trace(ctrl_snap)))
    checks["inject_evidence_complete"] = all(
        has_trace(snaps.get(p)) for p in inject_phases)
    checks["baseline_evidence_complete"] = bool(
        base is not None and snap_issues_ok(snaps.get("baseline")))

    values = []
    for p, inj in inj_list:
        values.append({"phase": p, "value": inj["value"], "hex": inj["hex"],
                       "exit_cause": inj["exit_cause"],
                       "alarm": inj["alarm"]})
    # per-channel before/after (program output)
    before = base["value"] if base else None
    after_vals = [v["value"] for v in values]
    differing = any(v != before for v in after_vals)
    return {
        "reference": {"value": ref, "hex": (hex(ref) if isinstance(ref, int)
                                            else None),
                      "description": ref_desc},
        "baseline": base,
        "control": ctrl,
        "inject": values,
        "checks": checks,
        "delta": {
            "baseline_to_inject": [
                _diff(before, v) for v in after_vals],
            "hex_before": (hex(before) if isinstance(before, int) else None),
            "hex_after": [hex(v) if isinstance(v, int) else None
                          for v in after_vals],
        },
        "output_changed": differing,
    }
