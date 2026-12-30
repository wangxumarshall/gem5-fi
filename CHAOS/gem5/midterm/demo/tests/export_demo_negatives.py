"""Export demo negative mutation tests as CSV rows (derived copies only)."""
import csv
import json
import re
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEMO = HERE.parent
sys.path.insert(0, str(DEMO))

import paths  # noqa
from cases import CASES  # noqa
from runner import latest_session  # noqa
import test_integration as TI  # noqa

ROOT = paths.RUNS_ROOT / "negative_demo"
COLS = ["test_id", "group", "source_evidence", "mutation", "expected",
        "actual_status", "actual_ok", "errors", "conforms", "fixture"]


def _mut_factory(spec):
    tid0, cid, desc, expected, kind = spec

    def run(tid):
        src = latest_session(cid)
        dst = ROOT / tid
        if dst.exists():
            shutil.rmtree(dst)
        shutil.copytree(src, dst)
        mp = dst / "evidence_manifest.json"
        if mp.exists():
            mp.unlink()
        if kind == "none":
            pass
        elif kind == "drop_inject":
            TI.edit_jsonl(dst / "inject-1/events.jsonl",
                          lambda r: None if r.get("event") == "inject" else r)
        elif kind == "dup_inject":
            p = dst / "inject-1/events.jsonl"
            lines = p.read_text().splitlines()
            inj = [l for l in lines if '"event":"inject"' in l or
                   '"event": "inject"' in l][0]
            lines.append(inj)
            p.write_text("\n".join(lines) + "\n")
        elif kind == "drop_consumer_retire":
            TI.edit_jsonl(dst / "inject-1/events.jsonl",
                          lambda r: None if r.get("type") == "consumer_retire"
                          else r)
        elif kind == "wrong_consumer_value":
            def mut(r):
                if r.get("type") == "consumer_retire":
                    r["src1_value"] = 12345
                return r
            TI.edit_jsonl(dst / "inject-1/events.jsonl", mut)
        elif kind == "drop_rename_target":
            TI.edit_jsonl(dst / "inject-1/events.jsonl",
                          lambda r: None if r.get("type") == "rename_target"
                          else r)
        elif kind == "mmu_drop_response":
            TI.rewrite_gz(dst / "inject-1/prop_evt.txt.gz",
                          lambda l: None if ("kind=memory_response" in l and
                                             "result_consumed=1" in l) else l)
        elif kind == "mmu_txn_mismatch":
            def mut(l):
                if "kind=memory_response" in l and "result_consumed=1" in l:
                    return re.sub(r"request_id=\S+", "request_id=999", l, 1)
                return l
            TI.rewrite_gz(dst / "inject-1/prop_evt.txt.gz", mut)
        elif kind == "mmu_drop_activation":
            TI.rewrite_gz(dst / "inject-1/prop_evt.txt.gz",
                          lambda l: None if "kind=mmu_fault_activate" in l
                          else l)
        elif kind == "mmu_drop_corrupt_tr":
            TI.rewrite_gz(dst / "inject-1/prop_evt.txt.gz",
                          lambda l: None if ("kind=translation_result" in l and
                                             "result_corrupted=1" in l) else l)
        elif kind == "drop_control_trace":
            (dst / "control/events.jsonl").unlink()
        elif kind == "mmu_drop_control_trace":
            (dst / "control/prop_evt.txt.gz").unlink()
        elif kind == "drop_control_dir":
            shutil.rmtree(dst / "control")
        elif kind == "control_mismatch":
            p = dst / "logs/control.log"
            p.write_text(re.sub(r"RESULT=0x[0-9a-fA-F]{16}",
                                "RESULT=0x0000000000000009", p.read_text()))
        elif kind == "drop_output":
            p = dst / "logs/inject-1.log"
            p.write_text(re.sub(r"RESULT=0x[0-9a-fA-F]{16}\n", "",
                                p.read_text()))
        elif kind == "alarm":
            p = dst / "logs/inject-1.log"
            txt = re.sub(r"MIDTERM_EXIT .*",
                         "MIDTERM_EXIT m5_fail instruction encountered 34",
                         p.read_text())
            p.write_text(txt + "m5_fail instruction encountered 34\n")
        elif kind == "sim_crash":
            p = dst / "logs/inject-1.log"
            p.write_text(p.read_text() + "panic: simulated crash\n")
        elif kind == "abnormal_exit":
            p = dst / "logs/inject-1.log"
            p.write_text(re.sub(r"MIDTERM_EXIT .*\n", "", p.read_text()))
        elif kind == "truncate_log":
            p = dst / "logs/inject-1.log"
            p.write_text("\n".join(p.read_text().splitlines()[:3]) + "\n")
        elif kind == "cross_run":
            shutil.copyfile(latest_session("iex") / "inject-1/events.jsonl",
                            dst / "inject-1/events.jsonl")
        elif kind == "config_mismatch":
            p = dst / "inject-1/selection.json"
            sel = json.loads(p.read_text())
            sel["model"] = "M002"
            p.write_text(json.dumps(sel, indent=2) + "\n")
        elif kind == "summary_only":
            (dst / "inject-1/events.jsonl").unlink()
        elif kind == "baseline_other_run":
            shutil.copyfile(latest_session("mmu") / "logs/baseline.log",
                            dst / "logs/baseline.log")
        v = TI.reanalyze(cid, dst)
        per = next((r["classification"] for r in v.get("per_run", [])
                    if r.get("phase") == "inject-1"), v["classification"])
        session_cls = v["classification"]
        actual = per
        if expected == "NOT_SDC":
            conforms = actual != "SDC" and session_cls != "SDC"
        else:
            conforms = actual in expected.split("/") and session_cls != "SDC"
        reasons = "; ".join(v.get("reasons", []))
        return dict(test_id=tid, group="Demo", source_evidence=cid,
                    mutation=desc, expected=expected, actual_status=actual,
                    actual_ok=conforms,
                    errors="session=%s; %s" % (session_cls, reasons),
                    conforms="YES" if conforms else "NO", fixture=str(dst))

    return run


SPECS = [
    ("D01", "iex", "删除注入事件 (inject)", "NOT_INJECTED", "drop_inject"),
    ("D02", "iex", "重复注入事件 (inject=2)", "INCONCLUSIVE", "dup_inject"),
    ("D03", "idu", "删除消费者提交 consumer_retire", "INCONCLUSIVE",
     "drop_consumer_retire"),
    ("D04", "idu", "消费者提交值被篡改为无关值", "INCONCLUSIVE",
     "wrong_consumer_value"),
    ("D05", "idu", "删除 rename_target (传播链缺证据步骤)", "INCONCLUSIVE",
     "drop_rename_target"),
    ("D06", "mmu", "删除 MMU 中间传播 memory_response", "INCONCLUSIVE",
     "mmu_drop_response"),
    ("D07", "mmu", "MMU request_id 事务错配", "INCONCLUSIVE",
     "mmu_txn_mismatch"),
    ("D08", "mmu", "删除 MMU 激活事件", "NOT_INJECTED",
     "mmu_drop_activation"),
    ("D09", "mmu", "删除 MMU 损坏翻译结果事件", "INCONCLUSIVE",
     "mmu_drop_corrupt_tr"),
    ("D10", "iex", "删除对照轨迹 events.jsonl", "INCONCLUSIVE",
     "drop_control_trace"),
    ("D11", "mmu", "删除 MMU 对照轨迹 prop_evt.txt.gz", "INCONCLUSIVE",
     "mmu_drop_control_trace"),
    ("D12", "iex", "删除整个对照运行目录", "INCONCLUSIVE",
     "drop_control_dir"),
    ("D13", "iex", "对照结果与基线/参考不一致", "INCONCLUSIVE",
     "control_mismatch"),
    ("D14", "iex", "删除最终程序输出 RESULT", "INCONCLUSIVE", "drop_output"),
    ("D15", "iex", "输出不同但程序主动报警 m5_fail", "DETECTED", "alarm"),
    ("D16", "iex", "输出不同但模拟器崩溃 panic", "SIMULATOR_ERROR",
     "sim_crash"),
    ("D17", "iex", "输出不同但程序异常结束 (无 MIDTERM_EXIT)", "CRASH",
     "abnormal_exit"),
    ("D18", "iex", "日志截断 (仅保留前 3 行)", "NOT_SDC", "truncate_log"),
    ("D19", "idu", "跨运行目录混用 (替换为 IEX 轨迹)", "NOT_INJECTED",
     "cross_run"),
    ("D20", "iex", "配置不一致 (selection model 改为 M002)", "INCONCLUSIVE",
     "config_mismatch"),
    ("D21", "iex", "仅保留摘要与 manifest，删除原始轨迹", "NOT_INJECTED",
     "summary_only"),
    ("D22", "iex", "基线与对照来自不同运行目录", "INCONCLUSIVE",
     "baseline_other_run"),
]


def main():
    ROOT.mkdir(parents=True, exist_ok=True)
    out = paths.RUNS_ROOT / "negative_demo_rows.csv"
    rows = []
    for spec in SPECS:
        row = _mut_factory(spec)(spec[0])
        rows.append(row)
        print("%s %-18s expected=%-18s actual=%-14s %s" % (
            row["test_id"], row["mutation"][:18], row["expected"],
            row["actual_status"], row["conforms"]))
    with out.open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=COLS)
        w.writeheader()
        w.writerows(rows)
    bad = [r for r in rows if r["conforms"] != "YES"]
    print("TOTAL", len(rows), "CONFORM", len(rows) - len(bad),
          "MISMATCH", len(bad), "->", out)
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
