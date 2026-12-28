"""Strict, side-effect-free evidence validation for midterm smoke runs.

Every public validator returns (ok, info) where info["status"] is PASS, FAIL
or INCOMPLETE and info["errors"] lists human-readable reasons. Only PASS maps
to ok=True. Missing evidence is never silently accepted for required traces.
"""
import csv
import gzip
import json
import shlex
from pathlib import Path

PASS, FAIL, INCOMPLETE = "PASS", "FAIL", "INCOMPLETE"

REQUIRED_TRACE = {
    "BPU": "events.jsonl", "Cache": "events.jsonl",
    "Dispatch": "events.csv", "FPU": "events.jsonl",
    "IDU": "events.jsonl", "IEX": "events.jsonl",
    "IFU": "events.jsonl", "ISU": "isu_trace.jsonl",
    "RF_WB": "events.csv", "RNU": "events.csv",
    "ROB": "rob_fault_events.csv", "lsu": "lsq_fwd_injections.log",
    "mmu-final": "prop_evt.txt.gz",
}


def _status_of(statuses):
    if FAIL in statuses:
        return FAIL
    if INCOMPLETE in statuses:
        return INCOMPLETE
    return PASS


def _result(status, errors=None, **info):
    info["status"] = status
    info["errors"] = list(errors or [])
    return status == PASS, info


def _read_json_file(path, label):
    path = Path(path)
    if not path.exists():
        return None, INCOMPLETE, ["missing %s: %s" % (label, path)]
    try:
        raw = path.read_text()
    except OSError as exc:
        return None, INCOMPLETE, ["unreadable %s: %s" % (label, exc)]
    if not raw.strip():
        return None, FAIL, ["empty %s: %s" % (label, path)]
    try:
        data = json.loads(raw)
    except (json.JSONDecodeError, ValueError) as exc:
        return None, FAIL, ["invalid JSON in %s: %s" % (label, exc)]
    if not isinstance(data, dict):
        return None, FAIL, ["%s is not a JSON object" % label]
    return data, PASS, []


def read_jsonl_strict(path, label):
    path = Path(path)
    if not path.exists():
        return None, INCOMPLETE, ["missing %s: %s" % (label, path)]
    try:
        raw = path.read_bytes()
    except OSError as exc:
        return None, INCOMPLETE, ["unreadable %s: %s" % (label, exc)]
    if not raw:
        return None, FAIL, ["empty %s: %s" % (label, path)]
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        return None, FAIL, ["invalid UTF-8 in %s: %s" % (label, exc)]
    rows = []
    errors = []
    for no, line in enumerate(text.splitlines(), 1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except (json.JSONDecodeError, ValueError) as exc:
            errors.append("%s line %d invalid JSON: %s" % (label, no, exc))
            continue
        if not isinstance(row, dict):
            errors.append("%s line %d is not a JSON object" % (label, no))
            continue
        rows.append(row)
    if errors:
        return rows, FAIL, errors
    if not rows:
        return None, FAIL, ["no records in %s: %s" % (label, path)]
    return rows, PASS, []


def read_prop_events_strict(path, label="prop_evt.txt.gz"):
    path = Path(path)
    if not path.exists():
        return None, INCOMPLETE, ["missing %s: %s" % (label, path)]
    if path.stat().st_size == 0:
        return None, FAIL, ["empty %s: %s" % (label, path)]
    rows = []
    header_seen = False
    errors = []
    try:
        with gzip.open(path, "rt") as stream:
            for no, line in enumerate(stream, 1):
                if line.startswith("# prop-evt"):
                    header_seen = True
                    continue
                if not line.startswith("PROP-EVT:"):
                    continue
                row = {}
                try:
                    tokens = shlex.split(line[len("PROP-EVT:"):])
                except ValueError as exc:
                    errors.append("%s line %d bad tokenization: %s" % (label, no, exc))
                    continue
                for token in tokens:
                    if "=" in token:
                        key, val = token.split("=", 1)
                        row[key] = val
                rows.append(row)
    except (OSError, EOFError, gzip.BadGzipFile, UnicodeDecodeError) as exc:
        return None, FAIL, ["corrupt or truncated gzip %s: %s" % (label, exc)]
    if errors:
        return rows, FAIL, errors
    if not header_seen:
        return None, FAIL, ["missing PROP-EVT header in %s" % label]
    if not rows:
        return None, FAIL, ["no PROP-EVT records in %s: %s" % (label, path)]
    return rows, PASS, []


def read_csv_strict(path, label):
    path = Path(path)
    if not path.exists():
        return None, INCOMPLETE, ["missing %s: %s" % (label, path)]
    if path.stat().st_size == 0:
        return None, FAIL, ["empty %s: %s" % (label, path)]
    try:
        with path.open(newline="") as stream:
            reader = csv.reader(stream)
            lines = list(reader)
    except (OSError, csv.Error, UnicodeDecodeError) as exc:
        return None, FAIL, ["invalid CSV %s: %s" % (label, exc)]
    if not lines:
        return None, FAIL, ["empty %s: %s" % (label, path)]
    header = lines[0]
    rows = []
    errors = []
    for no, cols in enumerate(lines[1:], 2):
        if not cols:
            continue
        if len(cols) != len(header):
            errors.append("%s line %d has %d columns, expected %d" % (
                label, no, len(cols), len(header)))
            continue
        rows.append(dict(zip(header, cols)))
    if errors:
        return rows, FAIL, errors
    return rows, PASS, []


def read_text_strict(path, label):
    path = Path(path)
    if not path.exists():
        return None, INCOMPLETE, ["missing %s: %s" % (label, path)]
    try:
        text = path.read_text(errors="replace")
    except OSError as exc:
        return None, INCOMPLETE, ["unreadable %s: %s" % (label, exc)]
    if not text.strip():
        return None, FAIL, ["empty %s: %s" % (label, path)]
    return text, PASS, []


def as_int(value):
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str) and value.strip():
        try:
            return int(value.strip(), 0)
        except ValueError:
            return None
    return None


def as_addr(value):
    if isinstance(value, int):
        return value
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        return int(value.strip(), 16)
    except ValueError:
        return None


def trace_integrity(rows, id_key="event_id", parent_key="parent_event_id",
                    label="trace", require_all=True):
    errors = []
    ids = {}
    for no, row in enumerate(rows):
        if id_key not in row:
            if require_all:
                errors.append("%s row %d missing %s" % (label, no, id_key))
            continue
        eid = as_int(row.get(id_key))
        if eid is None:
            errors.append("%s row %d invalid %s=%r" % (
                label, no, id_key, row.get(id_key)))
            continue
        if eid in ids:
            errors.append("%s duplicate %s=%s" % (label, id_key, eid))
        ids[eid] = row
    if parent_key:
        for no, row in enumerate(rows):
            if parent_key not in row:
                continue
            raw = row.get(parent_key)
            if raw in (None, "", 0, "0"):
                continue
            pid = as_int(raw)
            if pid is None:
                errors.append("%s row %d invalid %s=%r" % (
                    label, no, parent_key, raw))
            elif pid not in ids:
                errors.append("%s row %d references unknown parent %s" % (
                    label, no, pid))
    return errors


def load_run_config(out):
    """Load selection.json and config.json, checking model/enable identity."""
    out = Path(out)
    errors = []
    statuses = []
    sel, st, errs = _read_json_file(out / "selection.json", "selection.json")
    statuses.append(st)
    errors.extend(errs)
    cfg, st, errs = _read_json_file(out / "config.json", "config.json")
    statuses.append(st)
    errors.extend(errs)
    if sel is None:
        return None, None, _status_of(statuses), errors
    for key in ("platform", "unit", "inject", "model", "objects", "env",
                "workload", "gem5"):
        if key not in sel:
            errors.append("selection.json missing key %s" % key)
    if not isinstance(sel.get("objects"), dict):
        errors.append("selection.json objects must be an object")
        sel = None
    if not isinstance(sel.get("env"), dict):
        errors.append("selection.json env must be an object")
        sel = None
    if sel is None:
        return None, cfg, FAIL, errors
    if cfg is not None:
        found = {}
        stack = [cfg]
        while stack:
            node = stack.pop()
            if isinstance(node, dict):
                typ = node.get("type")
                if isinstance(typ, str):
                    found[typ] = node
                stack.extend(node.values())
            elif isinstance(node, list):
                stack.extend(node)
        for name, params in sel["objects"].items():
            cfg_obj = found.get(name)
            if cfg_obj is None:
                errors.append("config.json has no %s SimObject" % name)
                continue
            for key, want in params.items():
                if key == "traceFile" or key not in cfg_obj:
                    continue
                got = cfg_obj.get(key)
                if isinstance(want, (bool, int)) or isinstance(got, (bool, int)):
                    if as_int(got) != as_int(want) and got != want:
                        errors.append(
                            "config.json %s.%s=%r != selection %r" % (
                                name, key, got, want))
                elif str(got) != str(want):
                    errors.append(
                        "config.json %s.%s=%r != selection %r" % (
                            name, key, got, want))
            for key in ("mutationEnabled", "faultEnabled", "mmuFaultEnable"):
                if key in cfg_obj:
                    want = bool(sel.get("inject"))
                    if bool(cfg_obj.get(key)) != want:
                        errors.append(
                            "config.json %s.%s=%r inconsistent with inject=%r" % (
                                name, key, cfg_obj.get(key), want))
            if "countOnly" in cfg_obj:
                if bool(cfg_obj.get("countOnly")) == bool(sel.get("inject")):
                    errors.append("config.json %s.countOnly inconsistent with inject" % name)
            for key in ("model", "mmuFaultModel"):
                if key in cfg_obj and \
                        str(cfg_obj.get(key)).lower() != str(sel.get("model")).lower():
                    errors.append("config.json %s.%s=%r != selection model %r" % (
                        name, key, cfg_obj.get(key), sel.get("model")))
    status = FAIL if errors else _status_of(statuses)
    return sel, cfg, status, errors


def load_trace(unit, out):
    path = Path(out) / REQUIRED_TRACE[unit]
    label = REQUIRED_TRACE[unit]
    if label.endswith(".gz"):
        rows, st, errs = read_prop_events_strict(path, label)
    elif label.endswith(".jsonl"):
        rows, st, errs = read_jsonl_strict(path, label)
    elif label.endswith(".csv"):
        rows, st, errs = read_csv_strict(path, label)
    else:
        rows, st, errs = read_text_strict(path, label)
    return rows, st, errs


def count_injections(unit, rows, model):
    if unit == "BPU":
        count = sum(1 for r in rows
                    if r.get("type") == "eligible" and r.get("applied") is True)
    elif unit == "Cache":
        count = sum(1 for r in rows if r.get("Event") == "m001_inject")
    elif unit == "Dispatch":
        count = sum(1 for r in rows
                    if str(r.get("EventType", "")).startswith("FAULT_APPLIED"))
    elif unit == "FPU":
        count = sum(1 for r in rows if r.get("event") == "fault_inject")
    elif unit == "IDU":
        count = sum(1 for r in rows if r.get("type") == "inject")
    elif unit == "IEX":
        count = sum(1 for r in rows if r.get("event") == "inject")
    elif unit == "IFU":
        count = sum(1 for r in rows if r.get("event") == "inject")
    elif unit == "ISU":
        count = sum(1 for r in rows if r.get("event_type") == "fault_inject")
    elif unit == "RF_WB":
        target = (model or "M001") + "_INJECT"
        count = sum(1 for r in rows if r.get("event") == target)
    elif unit == "RNU":
        target = (model or "M001") + "_INJECT_SWAP"
        count = sum(1 for r in rows if r.get("EventType") == target)
    elif unit == "ROB":
        target = "inject_" + (model or "M001").lower()
        count = sum(1 for r in rows if r.get("event_type") == target)
    elif unit == "lsu":
        count = (rows or "").count("FaultType:")
    elif unit == "mmu-final":
        count = sum(1 for r in rows if r.get("kind") == "mmu_fault_activate")
    else:
        count = -1
    return count


def validate_baseline(out, expected_model=None):
    sel, cfg, st, errs = load_run_config(out)
    if sel is None:
        return _result(st, errs)
    if sel.get("unit") != "off" or sel.get("inject") is not False:
        errs.append("baseline selection must use unit=off and inject=false")
    if expected_model is not None and str(sel.get("model")) != str(expected_model):
        errs.append("baseline selection model %r != expected %r" % (
            sel.get("model"), expected_model))
    status = FAIL if errs else st
    return _result(status, errs, unit=sel.get("unit"), model=sel.get("model"))


def validate_generic(out, unit, phase, model, ordinal=None, control_dir=None):
    out = Path(out)
    sel, cfg, st, errors = load_run_config(out)
    errors = list(errors)
    statuses = [st]
    expected_inject = phase in ("inject", "masked")
    if sel is not None:
        want_unit = "off" if phase == "baseline" else unit
        if sel.get("unit") != want_unit:
            errors.append("selection unit %r != expected %r" % (
                sel.get("unit"), want_unit))
        if bool(sel.get("inject")) != expected_inject:
            errors.append("selection inject=%r != expected %r" % (
                sel.get("inject"), expected_inject))
        if model is not None and str(sel.get("model")) != str(model):
            errors.append("selection model %r != configured %r" % (
                sel.get("model"), model))
        if ordinal is not None and phase in ("inject", "masked"):
            obj = next(iter(sel.get("objects", {}).values()), {})
            if "targetOrdinal" in obj and as_int(obj["targetOrdinal"]) != ordinal:
                errors.append("targetOrdinal %r != ordinal %r" % (
                    obj["targetOrdinal"], ordinal))
            if "mmuEligibleEventIndex" in obj and as_int(
                    obj["mmuEligibleEventIndex"]) != ordinal:
                errors.append("mmuEligibleEventIndex %r != ordinal %r" % (
                    obj["mmuEligibleEventIndex"], ordinal))
    status = _status_of(statuses + ([FAIL] if errors else []))
    info = dict(unit=unit, phase=phase, model=model)
    if phase == "baseline":
        return _result(status, errors, **info)
    rows, tr_st, tr_errs = load_trace(unit, out)
    statuses.append(tr_st)
    errors.extend(tr_errs)
    if rows is not None:
        if unit in ("IDU", "mmu-final"):
            errors.extend(trace_integrity(rows, label=unit))
        elif isinstance(rows, list) and rows and isinstance(rows[0], dict):
            id_key = None
            for cand in ("event_id", "EventID", "eid"):
                if cand in rows[0]:
                    id_key = cand
                    break
            if id_key is not None:
                errors.extend(trace_integrity(rows, id_key=id_key,
                                              parent_key=None, label=unit,
                                              require_all=False))
        count = count_injections(unit, rows, model or (sel or {}).get("model"))
        info["injections"] = count
        want = 1 if expected_inject else 0
        if count != want:
            errors.append("%s %s injection count %d != expected %d" % (
                unit, phase, count, want))
    if errors:
        statuses.append(FAIL)
    status = _status_of(statuses)
    info["status"] = status
    info["errors"] = errors
    return status == PASS, info
