"""Load the source-derived fault-model catalog and export JSON/CSV views."""
import csv
from pathlib import Path

HERE = Path(__file__).resolve().parent
DATA = HERE / "catalog_data.txt"
UNITS_FILE = HERE / "units_meta.txt"

STATUS_FIELDS = (
    "implemented", "verified_injection", "verified_propagation",
    "sdc_reproduced",
)

# Real gem5 evidence recorded in this repository (regression/full-1 and
# regression/validation-hardening-20261228-224022).  Only these entries carry
# a verification flag; everything else stays "not yet verified".
VERIFIED = {
    ("BPU", "M002"): dict(injection="regression/full-1/BPU-inject"),
    ("Cache", "M001"): dict(injection="regression/full-1/Cache-inject"),
    ("Dispatch", "M003"): dict(injection="regression/full-1/Dispatch-inject"),
    ("FPU", "M001"): dict(injection="regression/full-1/FPU-inject"),
    ("IDU", "M001"): dict(injection="regression/full-1/IDU-inject",
                          propagation="regression/full-1/IDU-inject"),
    ("IEX", "M001"): dict(injection="regression/full-1/IEX-inject"),
    ("IFU", "M001"): dict(injection="regression/full-1/IFU-inject"),
    ("ISU", "M003"): dict(injection="regression/full-1/ISU-inject"),
    ("RF_WB", "M001"): dict(injection="regression/full-1/RF_WB-inject"),
    ("RNU", "M001"): dict(injection="regression/full-1/RNU-inject"),
    ("ROB", "M001"): dict(injection="regression/full-1/ROB-inject"),
    ("lsu", "M001"): dict(injection="regression/full-1/lsu-inject"),
    ("mmu-final", "M08"): dict(injection="regression/full-1/mmu-final-inject",
                               propagation="regression/full-1/mmu-final-inject"),
}

# Filled in by the demo run pipeline (real demo runs only).
RUNTIME_STATUS = HERE / "verified_runtime.json"


def _load_units():
    units = {}
    for line in UNITS_FILE.read_text().splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        (unit, unit_name, source, config, trace, structure,
         trace_fields) = line.split("|")
        units[unit] = dict(unit=unit, unit_name=unit_name, source=source,
                           config=config, trace=trace, structure=structure,
                           trace_fields=trace_fields)
    return units


def _runtime():
    if not RUNTIME_STATUS.exists():
        return {}
    import json
    try:
        return json.loads(RUNTIME_STATUS.read_text())
    except ValueError:
        return {}


def catalog():
    units = _load_units()
    runtime = _runtime()
    models = []
    for line in DATA.read_text().splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        (unit, mid, mname, cn, ftype, loc, act, timing, first, impact,
         params) = line.split("|")
        um = units[unit]
        ver = VERIFIED.get((unit, mid), {})
        rt = runtime.get("%s:%s" % (unit, mid), {})
        verified_injection = bool(ver.get("injection")) or bool(
            rt.get("verified_injection"))
        verified_propagation = bool(ver.get("propagation")) or bool(
            rt.get("verified_propagation"))
        sdc = bool(rt.get("sdc_reproduced"))
        if sdc:
            status = "sdc_reproduced"
        elif verified_propagation:
            status = "verified_propagation"
        elif verified_injection:
            status = "verified_injection"
        else:
            status = "not_verified"
        models.append(dict(
            unit=unit, unit_name=um["unit_name"], model_id=mid,
            model_name=mname, name_cn=cn, semantics="%s：%s" % (cn, mname),
            fault_type=ftype, fault_location=loc,
            microarch_structure=um["structure"],
            injection_params=params, activation_condition=act,
            timing=timing, expected_first_error=first,
            expected_propagation="%s → %s" % (first, impact),
            expected_impact=impact,
            telemetry_fields=um["trace_fields"],
            injection_evidence="注入事件计数与目标命中：%s/%s 轨迹" % (
                unit, um["trace"]),
            propagation_evidence=(
                "由事件 event_id/parent_event_id 与寄存器/地址字段关联构建"
                if verified_propagation else "尚未建立经校验的传播链证据"),
            source_path=um["source"], config_method=um["config"],
            implemented=True,
            verified_injection=verified_injection,
            verified_propagation=verified_propagation,
            sdc_reproduced=sdc,
            verification_status=status,
            linked_case=rt.get("case", ""),
            linked_evidence=ver.get("injection", rt.get("evidence", "")),
        ))
    return models


def units():
    return [u for u in _load_units().values()]


def get_unit(unit):
    for u in units():
        if u["unit"].lower() == unit.lower():
            return u
    return None


def get_model(unit, model_id):
    for m in catalog():
        if m["unit"].lower() == unit.lower() and \
                m["model_id"].lower() == model_id.lower():
            return m
    return None


def overview_stats():
    models = catalog()
    us = units()
    return dict(
        units=len(us),
        models=len(models),
        implemented=sum(1 for m in models if m["implemented"]),
        verified_injection=sum(1 for m in models if m["verified_injection"]),
        verified_propagation=sum(
            1 for m in models if m["verified_propagation"]),
        sdc_reproduced=sum(1 for m in models if m["sdc_reproduced"]),
        planned_cases=1200,
    )


CATALOG_COLS = [
    "unit", "unit_name", "model_id", "model_name", "name_cn", "semantics",
    "fault_type", "fault_location", "microarch_structure", "injection_params",
    "activation_condition", "timing", "expected_first_error",
    "expected_propagation", "expected_impact", "telemetry_fields",
    "injection_evidence", "propagation_evidence", "source_path",
    "config_method", "implemented", "verified_injection",
    "verified_propagation", "sdc_reproduced", "verification_status",
    "linked_case", "linked_evidence",
]

COVERAGE_COLS = [
    "unit", "model_id", "model_name", "name_cn", "implemented",
    "verified_injection", "verified_propagation", "sdc_reproduced",
    "verification_status", "linked_case", "linked_evidence",
]


def export_csv(catalog_path, coverage_path):
    models = catalog()
    catalog_path, coverage_path = Path(catalog_path), Path(coverage_path)
    with catalog_path.open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=CATALOG_COLS,
                           extrasaction="ignore")
        w.writeheader()
        for m in models:
            w.writerow(m)
    with coverage_path.open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=COVERAGE_COLS,
                           extrasaction="ignore")
        w.writeheader()
        for m in models:
            w.writerow(m)
    return catalog_path, coverage_path
