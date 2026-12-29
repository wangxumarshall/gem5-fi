"""Reproduce the two final Codex-reported acceptance defects on derived copies.

A: control/selection.json model M001 -> M999 (shared control config conflict).
B: delete inject-2 directory (missing middle repeat; inject-3 must keep id 3).
"""
import json
import shutil
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

from cases import CASES, host_reference  # noqa
from runner import latest_session  # noqa
from telemetry.analyze import analyze_session  # noqa


def reanalyze(cid, session):
    session = Path(session)
    case = dict(CASES[cid])
    case["expected_value"] = host_reference(cid)
    inj = sorted((d for d in session.iterdir()
                  if d.is_dir() and d.name.startswith("inject-")),
                 key=lambda d: int(d.name.split("-", 1)[1]))
    dirs = {"baseline": session / "baseline",
            "control": session / "control", "inject": inj}
    logs = {}
    for ph in ("baseline", "control"):
        logs[ph] = str(session / "logs" / (ph + ".log"))
    for d in inj:
        logs[d.name] = str(session / "logs" / (d.name + ".log"))
    run_meta = {"run_id": "repro", "git_commit": "repro", "gem5_sha256": "x",
                "workload_sha256": "x", "commands": [], "params": {},
                "seed": "det", "started": "", "finished": "",
                "duration_seconds": 0, "logs": logs,
                "planned_repeats": case["repeats"]}
    analyze_session(case, session, dirs, run_meta)
    sv = json.loads((session / "session_verdict.json").read_text())
    cc = json.loads((session / "config_consistency.json").read_text())
    rv = json.loads((session / "repeat_verdicts.json").read_text())
    return {
        "classification": sv["classification"],
        "sdc_ratio": sv["repeat_stats"].get("sdc_ratio_planned"),
        "full": sv["repeat_stats"].get("full_repeat_validation"),
        "config_consistent": cc.get("consistent"),
        "per_run": ", ".join("%s=%s" % (r["phase"], r["classification"])
                             for r in rv.get("runs") or []),
    }


def copy(cid, tmp, tag):
    dst = Path(tmp) / ("%s-%s" % (cid, tag))
    shutil.copytree(latest_session(cid), dst)
    mp = dst / "evidence_manifest.json"
    if mp.exists():
        mp.unlink()  # historical-compatible copy without manifest
    return dst


def main():
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else None
    rows = []
    with tempfile.TemporaryDirectory() as tmp:
        s = copy("iex", tmp, "A")
        p = s / "control/selection.json"
        sel = json.loads(p.read_text())
        sel["model"] = "M999"
        p.write_text(json.dumps(sel, indent=2) + "\n")
        r = reanalyze("iex", s)
        rows.append(("F01", "IEX control model M001 -> M999", r))
        s = copy("iex", tmp, "B")
        shutil.rmtree(s / "inject-2")
        r = reanalyze("iex", s)
        rows.append(("F02", "IEX inject-2 directory missing", r))
    for tid, desc, r in rows:
        print("%-4s %-40s -> %-14s ratio=%-4s full=%-4s config_ok=%-5s "
              "[%s]" % (tid, desc, r["classification"], r["sdc_ratio"],
                        r["full"], r["config_consistent"], r["per_run"]))
    if out:
        out.parent.mkdir(parents=True, exist_ok=True)
        lines = ["id,description,classification,sdc_ratio_planned,"
                 "full_repeat_validation,config_consistent,per_run"]
        for tid, desc, r in rows:
            lines.append("%s,%s,%s,%s,%s,%s,%s" % (
                tid, desc, r["classification"], r["sdc_ratio"], r["full"],
                r["config_consistent"], r["per_run"]))
        out.write_text("\n".join(lines) + "\n")


if __name__ == "__main__":
    main()
