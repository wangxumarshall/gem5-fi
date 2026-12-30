"""Parse raw gem5 run directories into a unit-level evidence snapshot.

Every raw trace format used by the 13 midterm units is handled here.  A
snapshot keeps the original record plus the source file and line number so
every derived telemetry event stays traceable to raw evidence.
"""
import csv
import gzip
import json
import re
import shlex
from pathlib import Path

from paths import MIDTERM

import sys
if str(MIDTERM) not in sys.path:
    sys.path.insert(0, str(MIDTERM))

import evidence_validation as ev  # noqa: E402

ANOMALY_RE = re.compile(
    r"panic|fatal|Traceback|SimException|assertion failed|SIGSEGV|Aborted|"
    r"exited with code 1", re.IGNORECASE)
RESULT_RE = re.compile(r"RESULT=0x([0-9a-fA-F]{16})")
HEXLINE_RE = re.compile(r"^([0-9a-fA-F]{16})\s*$", re.M)
MMU_PROBE_RE = re.compile(r"MMU_PROBE\s+(\S+)\s+(.*?)\s+(-?\d+)\s*$", re.M)
SE_DONE_RE = re.compile(r"^SE_DONE\s*$", re.M)
MIDTERM_EXIT_RE = re.compile(r"^MIDTERM_EXIT\s+(.*?)\s*$", re.M)

TRACE_FILES = {
    "BPU": "events.jsonl", "Cache": "events.jsonl",
    "Dispatch": "events.csv", "FPU": "events.jsonl",
    "IDU": "events.jsonl", "IEX": "events.jsonl",
    "IFU": "events.jsonl", "ISU": "isu_trace.jsonl",
    "RF_WB": "events.csv", "RNU": "events.csv",
    "ROB": "rob_fault_events.csv", "lsu": "lsq_fwd_injections.log",
    "mmu-final": "prop_evt.txt.gz",
}


def _read_json(path):
    try:
        return json.loads(Path(path).read_text())
    except (OSError, ValueError):
        return None


def _read_jsonl(path):
    rows, errors = [], []
    try:
        lines = Path(path).read_text(errors="replace").splitlines()
    except OSError as exc:
        return rows, ["unreadable %s: %s" % (path, exc)]
    for no, line in enumerate(lines, 1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except ValueError as exc:
            errors.append("%s line %d invalid JSON: %s" % (path.name, no, exc))
            continue
        if isinstance(row, dict):
            row = dict(row)
            row["_line"] = no
            rows.append(row)
    return rows, errors


def _read_csv(path):
    rows, errors = [], []
    try:
        with Path(path).open(newline="") as fh:
            lines = list(csv.reader(fh))
    except (OSError, csv.Error) as exc:
        return rows, ["unreadable %s: %s" % (path, exc)]
    if not lines:
        return rows, ["empty CSV %s" % path.name]
    header = lines[0]
    for no, cols in enumerate(lines[1:], 2):
        if not cols:
            continue
        if len(cols) != len(header):
            errors.append("%s line %d column mismatch" % (path.name, no))
            continue
        row = dict(zip(header, cols))
        row["_line"] = no
        rows.append(row)
    return rows, errors


def _read_prop_events(path):
    rows, errors = [], []
    try:
        with gzip.open(path, "rt") as fh:
            for no, line in enumerate(fh, 1):
                if not line.startswith("PROP-EVT:"):
                    continue
                try:
                    tokens = shlex.split(line[len("PROP-EVT:"):])
                except ValueError as exc:
                    errors.append("%s line %d bad tokens: %s" % (path.name, no, exc))
                    continue
                row = {}
                for token in tokens:
                    if "=" in token:
                        k, v = token.split("=", 1)
                        row[k] = v
                row["_line"] = no
                rows.append(row)
    except (OSError, EOFError, gzip.BadGzipFile, UnicodeDecodeError) as exc:
        errors.append("corrupt gzip %s: %s" % (path.name, exc))
    return rows, errors


def read_trace(unit, run_dir):
    path = Path(run_dir) / TRACE_FILES[unit]
    if not path.exists():
        return [], ["missing trace %s" % path.name], str(path)
    if unit == "mmu-final":
        rows, errs = _read_prop_events(path)
    elif path.suffix == ".jsonl":
        rows, errs = _read_jsonl(path)
    elif path.suffix == ".csv":
        rows, errs = _read_csv(path)
    else:
        try:
            text = path.read_text(errors="replace")
        except OSError as exc:
            return [], ["unreadable %s: %s" % (path, exc)], str(path)
        rows = [{"_line": i, "_text": l}
                for i, l in enumerate(text.splitlines(), 1) if l.strip()]
        errs = []
    if not rows and not errs:
        errs.append("empty trace %s" % path.name)
    return rows, errs, str(path)


def is_injection(unit, row, model=None):
    if unit == "BPU":
        return row.get("type") == "eligible" and row.get("applied") is True
    if unit == "Cache":
        return row.get("Event") == "m001_inject" or (
            str(row.get("Event", "")).endswith("_inject"))
    if unit == "Dispatch":
        return str(row.get("EventType", "")).startswith("FAULT_APPLIED")
    if unit == "FPU":
        return row.get("event") == "fault_inject"
    if unit == "IDU":
        return row.get("type") == "inject"
    if unit == "IEX":
        return row.get("event") == "inject"
    if unit == "IFU":
        return row.get("event") == "inject"
    if unit == "ISU":
        return row.get("event_type") == "fault_inject"
    if unit == "RF_WB":
        target = (model or "M001") + "_INJECT"
        return row.get("event") == target or row.get("event") == "M001_INJECT"
    if unit == "RNU":
        target = (model or "M001") + "_INJECT_SWAP"
        return row.get("EventType") == target
    if unit == "ROB":
        target = "inject_" + (model or "M001").lower()
        return row.get("event_type") == target
    if unit == "lsu":
        return "FaultType:" in row.get("_text", "")
    if unit == "mmu-final":
        return row.get("kind") == "mmu_fault_activate" and \
            row.get("outcome") == "activated"
    return False


def _parse_output(unit, run_dir, log_text, platform=None):
    out = {"stdout_value": None, "stdout_hex": None, "normal_exit": False,
           "exit_code": None, "exit_cause": None, "terminal": None,
           "alarm": None, "source": None}
    if unit == "mmu-final" or platform == "baremetal":
        term = Path(run_dir) / "system.terminal"
        if term.exists():
            text = term.read_text(errors="replace")
            out["terminal"] = text.strip()
            m = HEXLINE_RE.search(text)
            if m:
                out["stdout_hex"] = "0x" + m.group(1).lower()
                out["stdout_value"] = int(m.group(1), 16)
                out["source"] = "system.terminal"
        m = MMU_PROBE_RE.search(log_text or "")
        if m:
            out["exit_cause"] = m.group(2).strip()
            out["exit_code"] = int(m.group(3))
            out["normal_exit"] = m.group(2).strip().startswith("m5_exit")
            if "m5_fail" in m.group(2):
                out["alarm"] = "m5_fail:%d" % out["exit_code"]
            if out["stdout_value"] is None and "m5_fail" in m.group(2):
                # existing mmu.S encodes its observed read value in m5_fail
                out["stdout_value"] = out["exit_code"]
                out["source"] = "MMU_PROBE"
            out["source"] = out["source"] or "MMU_PROBE"
        return out
    m = RESULT_RE.search(log_text or "")
    if m:
        out["stdout_hex"] = "0x" + m.group(1).lower()
        out["stdout_value"] = int(m.group(1), 16)
        out["source"] = "stdout RESULT="
    m = MIDTERM_EXIT_RE.search(log_text or "")
    if m:
        out["exit_cause"] = m.group(1)
    anomaly = bool(ANOMALY_RE.search(log_text or ""))
    out["normal_exit"] = bool(m) and not anomaly and \
        "m5_fail" not in out.get("exit_cause", "")
    out["exit_code"] = 0 if out["normal_exit"] else None
    if not out["normal_exit"] and "m5_fail" in (log_text or ""):
        out["alarm"] = "m5_fail"
    return out


def snapshot(run_dir, log_path=None):
    run_dir = Path(run_dir)
    sel = _read_json(run_dir / "selection.json") or {}
    cfg = _read_json(run_dir / "config.json")
    unit = sel.get("unit", "off")
    model = sel.get("model")
    inject = bool(sel.get("inject"))
    log_path = Path(log_path) if log_path else run_dir / "run.log"
    log_text = ""
    if log_path.exists():
        log_text = log_path.read_text(errors="replace")
    elif (run_dir / "gem5.log").exists():
        log_path = run_dir / "gem5.log"
        log_text = log_path.read_text(errors="replace")
    anomalies = []
    if unit != "off" and log_path.exists():
        anomalies = sorted(set(
            m.group(0) for m in ANOMALY_RE.finditer(log_text)))
    stats = {}
    stats_path = run_dir / "stats.txt"
    if stats_path.exists():
        for line in stats_path.read_text(errors="replace").splitlines():
            for key in ("simSeconds", "simTicks", "numCycles", "hostSeconds",
                        "hostInstRate"):
                if line.startswith(key + " "):
                    parts = line.split()
                    if len(parts) >= 2:
                        try:
                            stats[key] = float(parts[1])
                        except ValueError:
                            stats[key] = parts[1]
    rows, errs, trace_path = ([], [], None)
    if unit in TRACE_FILES:
        rows, errs, trace_path = read_trace(unit, run_dir)
    inject_events = [r for r in rows if is_injection(unit, r, model)]
    activation = len(inject_events) > 0
    output = _parse_output(unit, run_dir, log_text, sel.get("platform"))
    issues = list(errs)
    if not (run_dir / "selection.json").exists():
        issues.append("missing selection.json")
    return dict(
        run_dir=str(run_dir), log_path=str(log_path),
        selection=sel, config_present=cfg is not None,
        unit=unit, model=model, platform=sel.get("platform"),
        inject=inject, stats=stats, trace_path=trace_path,
        rows=rows, trace_errors=errs,
        inject_events=inject_events,
        inject_count=len(inject_events),
        activation=activation,
        anomalies=anomalies, log_text=log_text,
        output=output, issues=issues,
        evidence_complete=not issues,
    )
