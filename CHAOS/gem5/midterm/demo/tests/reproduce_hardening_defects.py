"""Reproduce the three Codex-reported classifier defects on derived copies."""
import json
import re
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
from test_integration import edit_jsonl, rewrite_gz  # noqa


def reanalyze(cid, session):
    session = Path(session)
    case = dict(CASES[cid])
    case["expected_value"] = host_reference(cid)
    inj = sorted(d for d in session.iterdir()
                 if d.is_dir() and d.name.startswith("inject-"))
    dirs = {"baseline": session / "baseline", "control": session / "control",
            "inject": inj}
    logs = {ph: str(session / "logs" / (ph + ".log"))
            for ph in ("baseline", "control") + tuple(d.name for d in inj)}
    run_meta = {"run_id": "repro", "git_commit": "repro", "gem5_sha256": "x",
                "workload_sha256": "x", "commands": [], "params": {},
                "seed": "det", "started": "", "finished": "",
                "duration_seconds": 0, "logs": logs}
    analyze_session(case, session, dirs, run_meta)
    v = json.loads((session / "verdict.json").read_text())
    return v["classification"], v.get("priority_rule", "")


def copy(cid, tmp, tag):
    dst = Path(tmp) / ("%s-%s" % (cid, tag))
    shutil.copytree(latest_session(cid), dst)
    mp = dst / "evidence_manifest.json"
    if mp.exists():
        mp.unlink()  # isolate semantic checks from the integrity gate
    return dst


def main():
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else None
    lines = []
    with tempfile.TemporaryDirectory() as tmp:
        # --- Repeat defect (A/C/D)
        s = copy("iex", tmp, "A02")
        p = s / "logs/inject-2.log"
        p.write_text(p.read_text() + "panic: fake test panic\n")
        c, r = reanalyze("iex", s)
        lines.append(("A02", "IEX inject-2.log append panic", c, r))
        s = copy("idu", tmp, "A04")
        edit_jsonl(s / "inject-2/events.jsonl",
                   lambda x: None if x.get("type") == "consumer_retire" else x)
        c, r = reanalyze("idu", s)
        lines.append(("A04", "IDU inject-2 delete consumer_retire", c, r))
        s = copy("mmu", tmp, "A05")
        rewrite_gz(s / "inject-3/prop_evt.txt.gz",
                   lambda l: None if ("kind=lsu_request" in l or
                                      "kind=rf_writeback" in l or
                                      "kind=consumer" in l) else l)
        c, r = reanalyze("mmu", s)
        lines.append(("A05", "MMU inject-3 delete lsu_request/rf_writeback/"
                             "consumer", c, r))
        # --- Config defect (B01)
        s = copy("iex", tmp, "B01")
        p = s / "inject-1/selection.json"
        sel = json.loads(p.read_text())
        sel["inject"] = False
        p.write_text(json.dumps(sel, indent=2) + "\n")
        c, r = reanalyze("iex", s)
        lines.append(("B01", "IEX inject-1 selection inject=false", c, r))
        # --- Numeric defect (C01)
        s = copy("iex", tmp, "C01")
        p = s / "logs/inject-1.log"
        p.write_text(re.sub(r"RESULT=0x[0-9a-fA-F]{16}",
                            "RESULT=0x0000000000000099", p.read_text()))
        c, r = reanalyze("iex", s)
        lines.append(("C01", "IEX inject-1 RESULT 8 -> 153", c, r))
    for tid, desc, c, r in lines:
        print("%-4s %-52s -> %-16s (%s)" % (tid, desc, c, r))
    if out:
        out.write_text("\n".join("%s,%s,%s,%s" % x for x in lines) + "\n")


if __name__ == "__main__":
    main()
