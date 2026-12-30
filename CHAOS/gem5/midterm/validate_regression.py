"""Offline re-validation of a midterm regression evidence directory."""
import argparse
import csv
import json
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import smoke  # noqa: E402
from evidence_validation import PASS  # noqa: E402

UNITS = {
    "BPU": "M002", "Cache": "M001", "Dispatch": "M003", "FPU": "M001",
    "IDU": "M001", "IEX": "M001", "IFU": "M001", "ISU": "M003",
    "RF_WB": "M001", "RNU": "M001", "ROB": "M001",
    "lsu": "CHAOSLSQFwd", "mmu-final": "M08",
}
ANOMALY = re.compile(
    r"panic|fatal|Traceback|SimException|assertion failed|SIGSEGV|Aborted",
    re.IGNORECASE)


def selection_ordinal(run_dir):
    sel = json.loads((Path(run_dir) / "selection.json").read_text())
    obj = next(iter(sel.get("objects", {}).values()), {})
    return obj.get("targetOrdinal", obj.get("mmuEligibleEventIndex"))


def expected_runs(root):
    runs = [("off-baseline", "off", "baseline", None, None)]
    for unit, model in UNITS.items():
        if unit == "mmu-final":
            runs.append(("mmu-final-baseline", unit, "baseline", model, None))
        runs.append((unit + "-control", unit, "control", model, None))
    for unit, model in UNITS.items():
        inject = root / (unit + "-inject")
        if inject.is_dir():
            runs.append((unit + "-inject", unit, "inject", model,
                         selection_ordinal(inject)))
    for name, unit, model in (
            ("IDU-ord1-masked", "IDU", "M001"),
            ("mmu-final-ord1-masked", "mmu-final", "M08")):
        if (root / name).is_dir():
            runs.append((name, unit, "masked", model, 1))
    return runs


def check_log(root, name, unit, phase):
    path = root / (name + ".log")
    if not path.exists():
        return False, ["missing log"]
    text = path.read_text(errors="replace")
    issues = []
    if ANOMALY.search(text):
        issues.append("simulator anomaly token in log")
    if unit == "mmu-final":
        probe_phase = "inject" if phase in ("inject", "masked") else phase
        if "MMU_PROBE " + probe_phase + " " not in text:
            issues.append("missing MMU_PROBE line")
    elif "SE_DONE" not in text or "MIDTERM_EXIT" not in text:
        issues.append("missing SE_DONE/MIDTERM_EXIT")
    return not issues, issues


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--csv", type=Path)
    args = parser.parse_args(argv)
    root = args.directory.resolve()
    rows = []
    for name, unit, phase, model, ordinal in expected_runs(root):
        out = root / name
        log_ok, log_issues = check_log(root, name, unit, phase)
        ok, info = smoke.validate_run_evidence(
            out, unit, phase, ordinal, model,
            control_dir=(root / "IDU-control") if unit == "IDU" else None)
        errors = list(info.get("errors", [])) + log_issues
        rows.append(dict(
            run=name, unit=unit, phase=phase, model=model,
            ordinal=ordinal if ordinal is not None else "",
            status=info.get("status", "UNKNOWN"), verified=ok,
            log_ok=log_ok, errors="; ".join(errors), result_dir=str(out)))
        print("%-28s %-10s verified=%-5s log_ok=%-5s %s" % (
            name, info.get("status"), ok, log_ok, rows[-1]["errors"]),
            flush=True)
    cols = ["run", "unit", "phase", "model", "ordinal", "status",
            "verified", "log_ok", "errors", "result_dir"]
    if args.csv:
        args.csv.parent.mkdir(parents=True, exist_ok=True)
        with args.csv.open("w", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=cols)
            writer.writeheader()
            writer.writerows(rows)
    bad = [r for r in rows if not (r["verified"] and r["log_ok"])]
    print("TOTAL", len(rows), "PASS", len(rows) - len(bad),
          "FAIL", len(bad), flush=True)
    if bad:
        sys.exit("Offline validation failed: " +
                 ", ".join(r["run"] for r in bad))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
