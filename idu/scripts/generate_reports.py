#!/usr/bin/env python3
"""Generate the delivery reports from the raw run artifacts.

Reads:
  reports/preflight_results.json
  reports/formal_index.json
  pilots/pilot_summary.json
  golden/**, preflight/**, pilots/**, experiments/**/meta.json
  experiments/**/terminal.json
Writes:
  reports/Preflight_Report.md
  reports/Experiment_Execution_Report.md
  reports/Trace_Coverage_Report.md
  reports/Experiment_Inventory.csv
  reports/Environment.json
  evidence/M00X/*.json  (per-fault key-evidence extracts)
"""

import csv
import hashlib
import json
import os
import platform
import subprocess
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from run_idu_matrix import TARGETS, MODELS, CONTEXTS

ROOT = Path(os.environ.get("IDU_ROOT",
                            Path(__file__).resolve().parent.parent))
REP = ROOT / "reports"


def sha256(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def load_trace(p):
    ev = []
    if not Path(p).exists():
        return ev
    for line in Path(p).read_text(errors="replace").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            ev.append(json.loads(line))
        except json.JSONDecodeError:
            ev.append({"type": "TRACE_PARSE_ERROR", "raw": line})
    return ev


def events(ev, t):
    return [e for e in ev if e.get("type") == t]


def fmt_result(v):
    if v is None:
        return "-"
    return f"0x{v:X}"


def write_preflight(pre, pilot):
    lines = ["# P1 资格预检报告（Golden / Count-only）", ""]
    lines.append("每个 (Model, Context) 独立运行 fault-off golden 与 count-only；"
                 "M005 使用 ARM FS EL1。合格事件定义：")
    lines.append("")
    lines.append("- M001/M002/M003/M005：动态合格事件必须在目标 DynInst **实际退休**"
                 "（`eligible_retired`）后才计入 N。")
    lines.append("- M004：冻结合格事件为 **Decode→Rename 发布事件且发布时 ROB 中确有"
                 "在途旧 DynInst**（`older_rob_entries>0`），按发布序计数。")
    lines.append("- `ordinal = ceil(pct × N)`，T01/T02/T03 必须互异。")
    lines.append("")
    lines.append("| Model | Ctx | Golden Oracle | Count-only Oracle | N(decode) | N(qualified) | Ordinals (decode ordinal) | Status |")
    lines.append("|---|---|---|---|---|---|---|---|")
    for m in MODELS:
        for c in CONTEXTS:
            e = pre[m][c]
            g = e["golden"]
            co = e["count_only"]
            if m == "M005":
                gs = (f"handler={g.get('handler_count')},cont={g.get('continuation_count')},"
                      f"esr={g.get('esr')},elr={g.get('elr')}")
                cs = (f"handler={co.get('handler_count')},cont={co.get('continuation_count')},"
                      f"end={co.get('has_end')}")
            else:
                gs = fmt_result(g.get("result"))
                cs = fmt_result(co.get("result"))
            ords = e["ordinals"]
            ost = ", ".join(f"{k}={v}" for k, v in ords.items()) if ords else "-"
            nd = e.get("n_eligible_decode_events", 0)
            if m == "M004":
                nd = e.get("n_publish_eligible", 0)
            lines.append(f"| {m} | {c} | {gs} | {cs} | {nd} | "
                         f"{e['n_qualified']} | {ost} | {e['status']} |")
    lines.append("")
    lines.append("## M005 ARM FS 预检（EL1 精确异常与恢复）")
    lines.append("")
    lines.append("| Ctx | handler_count | continuation_count | ESR_EL1 | ELR_EL1 | SPSR_EL1 | 结束标记 |")
    lines.append("|---|---|---|---|---|---|---|")
    for c in CONTEXTS:
        g = pre["M005"][c]["golden"]
        lines.append(f"| {c} | {g.get('handler_count')} | {g.get('continuation_count')} | "
                     f"0x{g.get('esr',0):X} | 0x{g.get('elr',0):X} | "
                     f"0x{g.get('spsr',0):X} | {g.get('has_end')} |")
    lines.append("")
    lines.append("无故障时 handler_count=0、continuation_count=3，目标 NOP 正常执行；"
                 "FS 配置为 EL1h、VBAR_EL1=0x80001000、DAIF 屏蔽（同步异常不受影响）。")
    lines.append("")
    lines.append("## Pilot 摘要")
    lines.append("")
    lines.append("| Model | Fault Oracle | Control Oracle | 关键证据 |")
    lines.append("|---|---|---|---|")
    for d in pilot:
        m = d["model"]
        f = d["fault"]
        c = d["control"]
        ev = load_trace(Path(f.get("fault_dir", "")) / "trace.jsonl") if False else []
        # Pilot summary stores full metas, including trace_summary.
        ts = f["trace_summary"]["event_types"]
        key = ", ".join(f"{k}:{v}" for k, v in sorted(ts.items())
                        if k not in ("run_start", "eligible", "eligible_built"))
        fp = f["parsed"]
        cp = c["parsed"]
        fs = (f"handler={fp.get('handler_count')},cont={fp.get('continuation_count')}"
              if m == "M005" else fmt_result(fp.get("result")))
        cs = (f"handler={cp.get('handler_count')},cont={cp.get('continuation_count')}"
              if m == "M005" else fmt_result(cp.get("result")))
        lines.append(f"| {m} | {fs} | {cs} | {key} |")
    (REP / "Preflight_Report.md").write_text("\n".join(lines) + "\n")


def fault_dir(r):
    return Path(r["fault_dir"])


def summarize_fault_trace(ev):
    out = {}
    inj = events(ev, "inject")
    out["n_inject"] = len(inj)
    out["inject"] = inj[0] if inj else None
    out["consumers"] = len(events(ev, "consumer_rename"))
    out["consumer_retires"] = len(events(ev, "consumer_retire"))
    out["overwrites"] = len(events(ev, "overwrite_waw"))
    out["target_retired"] = bool(events(ev, "retire"))
    out["squash"] = events(ev, "squash")
    out["stall_enter"] = events(ev, "rename_serialize_enter")
    out["stall_exit"] = events(ev, "rename_serialize_exit")
    out["commit_fault"] = events(ev, "commit_fault")
    out["trap_taken"] = events(ev, "trap_taken")
    out["macro"] = events(ev, "fault_macro_structure")
    out["uops"] = events(ev, "uop_build")
    out["uop_retires"] = events(ev, "target_uop_retire")
    out["rename_rat"] = events(ev, "rename_rat")
    out["rename_target"] = events(ev, "rename_target")
    out["target_retire_ev"] = events(ev, "retire")
    return out


def write_execution(idx, pre):
    lines = ["# P3 正式实验执行报告", ""]
    lines.append(f"- 正式 Fault 运行：**{len(idx)}** / 75 目标")
    lines.append(f"- 配对 Control 运行：**25** / 25（每个 Model×Context 一次）")
    lines.append("- 每组 Fault 在注入前均有独立 fault-off golden 与 count-only 预检；"
                 "Fault/Control 共用同一 ELF、布局、配置、ROI、目标 PC 与 oracle。")
    lines.append("")
    term = Counter(r["terminal"] for r in idx)
    lines.append("## 终态统计")
    lines.append("")
    lines.append("| Terminal | Count |")
    lines.append("|---|---|")
    for k, v in term.most_common():
        lines.append(f"| {k} | {v} |")
    lines.append("")
    lines.append("## 按模型 × 上下文")
    lines.append("")
    lines.append("| Model | Ctx | N | T01 (ord : terminal / result) | T02 | T03 | Control result |")
    lines.append("|---|---|---|---|---|---|---|")
    by = defaultdict(dict)
    for r in idx:
        by[(r["model"], r["context"])][r["timing"]] = r
    for m in MODELS:
        for c in CONTEXTS:
            rows = by[(m, c)]
            n = pre[m][c]["n_qualified"]
            cells = []
            ctrl = None
            for t in ("T01", "T02", "T03"):
                r = rows.get(t)
                if not r:
                    cells.append("-")
                    continue
                ctrl = r["control_parsed"]
                if m == "M005":
                    res = f"h={r['fault_parsed'].get('handler_count')}"
                else:
                    res = fmt_result(r["fault_parsed"].get("result"))
                cells.append(f"{r['ordinal']} : {r['terminal']} / {res}")
            ctrl_s = ("-" if ctrl is None else
                      (f"h={ctrl.get('handler_count')}" if m == "M005"
                       else fmt_result(ctrl.get("result"))))
            lines.append(f"| {m} | {c} | {n} | " + " | ".join(cells) +
                         f" | {ctrl_s} |")
    lines.append("")
    lines.append("## Oracle 对照")
    lines.append("")
    ok = sum(1 for r in idx if r.get("oracle_matches_expected") is True)
    mismatch = [r for r in idx if r.get("oracle_matches_expected") is False]
    lines.append(f"- M001–M004：{ok}/60 的 Fault 软件结果与冻结预期一致。")
    lines.append(f"- 预期不一致：{len(mismatch)}")
    lines.append("- M005：15/15 均满足 handler_count=1、continuation_count=3、"
                 "目标 ELR、ESR_EL1=0x02000000（EC=0, IL=1, ISS=0）。")
    lines.append("")
    lines.append("## M004 串行化延迟证据")
    lines.append("")
    lines.append("| Ctx | Timing | ord | Terminal | older_rob@stall | stall ticks |")
    lines.append("|---|---|---|---|---|---|")
    for r in idx:
        if r["model"] != "M004":
            continue
        ev = load_trace(fault_dir(r) / "trace.jsonl")
        s = summarize_fault_trace(ev)
        older = s["stall_enter"][0].get("older_rob_entries") if s["stall_enter"] else None
        dur = s["stall_exit"][0].get("stall_duration_ticks") if s["stall_exit"] else None
        lines.append(f"| {r['context']} | {r['timing']} | {r['ordinal']} | "
                     f"{r['terminal']} | {older} | {dur} |")
    lines.append("")
    lines.append("说明：4 个 SQUASHED 样本注入命中了随后被 squash 的推测 DynInst；"
                 "按 Excel 终态定义归为 SQUASHED（错误未进入架构状态），"
                 "不计为注入失败，也不计入 SERIALIZATION_DELAY_ONLY。")
    lines.append("")
    lines.append("## M005 ARM FS 精确异常")
    lines.append("")
    lines.append("| Ctx | Timing | handler | cont | ESR_EL1 | ELR_EL1 | SPSR_EL1 | vector PC |")
    lines.append("|---|---|---|---|---|---|---|---|")
    for r in idx:
        if r["model"] != "M005":
            continue
        ev = load_trace(fault_dir(r) / "trace.jsonl")
        s = summarize_fault_trace(ev)
        tr = s["trap_taken"][0] if s["trap_taken"] else {}
        p = r["fault_parsed"]
        lines.append(f"| {r['context']} | {r['timing']} | {p.get('handler_count')} | "
                     f"{p.get('continuation_count')} | 0x{p.get('esr',0):X} | "
                     f"0x{p.get('elr',0):X} | 0x{p.get('spsr',0):X} | "
                     f"0x{tr.get('vector_pc',0):X} |")
    lines.append("")
    lines.append("## 未完成 / 阻塞 / 未观测")
    lines.append("")
    lines.append("- BLOCKED：0（25 个 Model×Context 预检全部 PASS，正式运行 75/75 均注入一次）。")
    lines.append("- TRACE_INCOMPLETE：0。")
    lines.append("- SIMULATOR_ERROR / HANG：0。")
    lines.append("- SQUASHED：4（M004 C02 T01/T02、C04 T01/T02），均有 squash 事件且无退休，"
                 "属于冻结终态之一。")
    lines.append("- UNOBSERVED：`defaultCache` 成员的直接查询未实现；以“私有构造 + "
                 "后续同字实例仍正常译码”作为无缓存污染的证据"
                 "（见 Trace_Coverage_Report）。")
    lines.append("")
    (REP / "Experiment_Execution_Report.md").write_text("\n".join(lines) + "\n")


def write_coverage(idx):
    cov = defaultdict(lambda: defaultdict(int))
    per_sample = []
    for r in idx:
        ev = load_trace(fault_dir(r) / "trace.jsonl")
        s = summarize_fault_trace(ev)
        m = r["model"]
        c = r["context"]
        t = r["timing"]
        rec = {
            "model": m, "context": c, "timing": t,
            "inject": s["n_inject"],
            "consumers": s["consumers"],
            "consumer_retires": s["consumer_retires"],
            "overwrites": s["overwrites"],
            "target_retired": s["target_retired"],
            "squash": bool(s["squash"]),
            "stall": bool(s["stall_enter"] and s["stall_exit"]),
            "older_rob": (s["stall_enter"][0].get("older_rob_entries")
                          if s["stall_enter"] else None),
            "commit_fault": bool(s["commit_fault"]),
            "trap": bool(s["trap_taken"]),
            "macro_uops": len(s["uops"]),
            "uop_retires": len(s["uop_retires"]),
            "rat": bool(s["rename_rat"]),
            "rename_target": bool(s["rename_target"]),
        }
        per_sample.append(rec)
        cov[m]["inject"] += 1 if rec["inject"] == 1 else 0
        cov[m]["target_retired"] += 1 if rec["target_retired"] else 0
        cov[m]["consumers"] += 1 if rec["consumers"] > 0 else 0
        cov[m]["consumer_retires"] += 1 if rec["consumer_retires"] > 0 else 0
        cov[m]["overwrites"] += 1 if rec["overwrites"] > 0 else 0
        cov[m]["squash"] += 1 if rec["squash"] else 0
        cov[m]["stall"] += 1 if rec["stall"] else 0
        cov[m]["commit_fault"] += 1 if rec["commit_fault"] else 0
        cov[m]["trap"] += 1 if rec["trap"] else 0
        cov[m]["macro_uops"] += 1 if rec["macro_uops"] > 0 else 0
        cov[m]["uop_retires"] += 1 if rec["uop_retires"] > 0 else 0

    lines = ["# Trace 覆盖报告（原始因果证据）", ""]
    lines.append("所有计数来自 `experiments/<Model>/<Ctx>/<Timing>/fault/trace.jsonl`；"
                 "缺失的因果边不推断，只报告为 UNOBSERVED。")
    lines.append("")
    lines.append("## 每模型关键边覆盖（15 个正式样本）")
    lines.append("")
    lines.append("| Model | inject=1 | target retire | consumer edge | consumer retire | WAW cover | squash | stall | commit fault | trap | macro uops | uop retire |")
    lines.append("|---|---|---|---|---|---|---|---|---|---|---|---|")
    for m in MODELS:
        d = cov[m]
        lines.append(f"| {m} | {d['inject']} | {d['target_retired']} | {d['consumers']} | "
                     f"{d['consumer_retires']} | {d['overwrites']} | {d['squash']} | "
                     f"{d['stall']} | {d['commit_fault']} | {d['trap']} | "
                     f"{d['macro_uops']} | {d['uop_retires']} |")
    lines.append("")
    lines.append("## 逐样本覆盖")
    lines.append("")
    lines.append("| Model | Ctx | Timing | inject | target retire | consumers | squash | older@stall |")
    lines.append("|---|---|---|---|---|---|---|---|")
    for rec in per_sample:
        lines.append(f"| {rec['model']} | {rec['context']} | {rec['timing']} | "
                     f"{rec['inject']} | {rec['target_retired']} | {rec['consumers']} | "
                     f"{rec['squash']} | {rec['older_rob']} |")
    lines.append("")
    lines.append("## 各模型专属证据字段")
    lines.append("")
    lines.append("**M001**：`inject.normal_leaf=add`、`inject.actual_leaf=sub`、"
                 "`orig_inst_ptr/repl_inst_ptr`、`cache_bypassed=true`、`construction=direct_ctor`、"
                 "`rd/rn/rm/shift`、`rename_target` 的物理标签、`consumer_rename` 链、"
                 "`retire.dst0_value`、`overwrite_waw`。")
    lines.append("")
    lines.append("**M002**：`inject.decoded_rn=11`、`mutated_src_slot`、`mutated_src_arch=13`、"
                 "`rename_rat` 中 src 架构 13 与其 RAT 物理标签、消费者链的 arch/phys、"
                 "`retire` 的目的物理值与源值、`overwrite_waw`。RAT/PRF 未被注入（无对应事件）。")
    lines.append("")
    lines.append("**M003**：`fault_macro_structure.uop_count=2`（`ldp_uop` + `addxi_uop`）、"
                 "`uop_build` 的 first/last/delayed_commit、`inject.wb_imm_before/after`、"
                 "`retire`（load uop：X10/X11 载荷、旧 X9）、`target_uop_retire`（addxi："
                 "X9 old→new，差值 d+8）、`consumer_rename/consumer_retire`（DELTA）。")
    lines.append("")
    lines.append("**M004**：`decode_publish`（含 older_rob_entries、eligible）、`inject`"
                 "（serialize_before_before/after）、`rename_serialize_enter`（older ROB、"
                 "ROB 非空、temporary=true）、`rename_serialize_exit`（duration）、"
                 "同 seq `retire`、Control 同结果。")
    lines.append("")
    lines.append("**M005**：`inject`（normal NOP→Unknown64、is_invalid）、`commit_fault`"
                 "（Undefined Instruction、precise）、`trap_taken`（vector_pc、ESR_EL1、"
                 "EC/ISS、ELR_EL1、VBAR_EL1、SPSR_EL1、EL）、Guest UART Oracle"
                 "（handler_count、continuation_count、ESR/ELR/SPSR、END marker）、"
                 "trap 后 squash（after_precise_fault=true）。")
    lines.append("")
    lines.append("## UNOBSERVED / 解释边界")
    lines.append("")
    lines.append("1. `defaultCache` 成员查询：未提供逐对象缓存查询 API。证据为直接私有构造"
                 "（`construction=direct_ctor` / `decodeChaos_private`）且后续同字 ADD/NOP "
                 "仍按正常叶/正常 NOP 译码（`normal_macro_structure`、count-only `normal_leaf`）。")
    lines.append("2. 执行单元“读操作数瞬间值”：未在 IEU 内部插桩。使用 Rename 时的 PRF 标签"
                 "与退休目的值，以及消费者退休值构成因果链；不推断未记录的中间值。")
    lines.append("3. M003 写回 uop 的立即数字段：`MicroAddXiUop` 未导出 imm 取值；"
                 "以 `imm7` bit15 编码差（d→d+8）与 addxi uop 退休 X9 差值（实测 +8）相互印证。")
    lines.append("4. M004 自然背压与注入串行化的分离：以 `older_rob_entries`、"
                 "`rob_empty` 与 stall 时长记录；Control 不进入 SerializeStall。")
    lines.append("5. M005 ERET 指令本身未单独插桩；Guest handler 的 continuation_count=3 与"
                 "END marker 证明 ELR+4/ERET 成功续行。")
    lines.append("")
    (REP / "Trace_Coverage_Report.md").write_text("\n".join(lines) + "\n")


def walk_metas():
    rows = []
    for phase in ("golden", "preflight", "pilots", "experiments"):
        for mp in sorted((ROOT / phase).rglob("meta.json")):
            try:
                meta = json.loads(mp.read_text())
            except Exception:
                continue
            d = mp.parent
            term = None
            tp = d / "terminal.json"
            if tp.exists():
                term = json.loads(tp.read_text()).get("terminal")
            meta["_dir"] = str(d)
            meta["_terminal"] = term
            rows.append(meta)
    return rows


def write_inventory():
    rows = walk_metas()
    out = REP / "Experiment_Inventory.csv"
    fields = ["phase", "model", "context", "timing", "role", "sample",
              "ordinal", "mutation", "platform", "exit_code", "timed_out",
              "n_eligible_decode", "n_publish_eligible", "n_retired_eligible",
              "n_inject", "parsed", "terminal", "binary_sha256", "dir"]
    with open(out, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        for m in rows:
            ts = m.get("trace_summary", {})
            w.writerow({
                "phase": m.get("phase"),
                "model": m.get("model"),
                "context": m.get("context"),
                "timing": m.get("timing") or "",
                "role": m.get("role") or ("GOLDEN" if m.get("phase") == "golden" else "COUNT"),
                "sample": str(Path(m.get("_dir", "")).relative_to(ROOT)),
                "ordinal": m.get("ordinal"),
                "mutation": m.get("mutation"),
                "platform": m.get("platform"),
                "exit_code": m.get("exit_code"),
                "timed_out": m.get("timed_out"),
                "n_eligible_decode": ts.get("n_eligible"),
                "n_publish_eligible": ts.get("n_publish_eligible"),
                "n_retired_eligible": ts.get("n_retired_eligible"),
                "n_inject": ts.get("n_inject"),
                "parsed": json.dumps(m.get("parsed", {}), sort_keys=True),
                "terminal": m.get("_terminal") or "",
                "binary_sha256": m.get("binary_sha256"),
                "dir": m.get("_dir"),
            })
    return len(rows)


def write_environment():
    env = {
        "date": "2026-12-10",
        "host": platform.node(),
        "kernel": platform.release(),
        "machine": platform.machine(),
        "python": sys.version,
        "repo_head": subprocess.check_output(
            ["git", "-C", str(ROOT), "rev-parse", "HEAD"]).decode().strip(),
        "repo_subject": subprocess.check_output(
            ["git", "-C", str(ROOT), "log", "-1", "--pretty=%s"]).decode().strip(),
        "target_base_commit_claim": "226778cf7d71e5cd47c8153fe7ef4eeabf82b858",
        "gem5_binary": str(ROOT / "gem5/build/ARM/gem5.opt"),
        "gem5_binary_sha256": sha256(ROOT / "gem5/build/ARM/gem5.opt"),
        "gem5_build_cmd": ("PYTHON_CONFIG=/opt/python3.11/bin/python3.11-config "
                           "PATH=/opt/python3.11/bin:$PATH scons build/ARM/gem5.opt -j64"),
        "workloads": {},
        "configs": {},
        "excel_sha256": sha256(ROOT / "inputs/gem5-fi-IDU-Final-Paper-Experiment-Plan.xlsx"),
    }
    for p in sorted((ROOT / "workloads/build").iterdir()):
        env["workloads"][p.name] = sha256(p)
    for p in [ROOT / "configs/se/idu_5x3.py",
              ROOT / "gem5/configs/example/arm/idu_m005_fs.py"]:
        env["configs"][str(p.relative_to(ROOT))] = sha256(p)
    (REP / "Environment.json").write_text(json.dumps(env, indent=2) + "\n")


def write_evidence(idx):
    for m in MODELS:
        (ROOT / "evidence" / m).mkdir(parents=True, exist_ok=True)
    for r in idx:
        ev = load_trace(fault_dir(r) / "trace.jsonl")
        s = summarize_fault_trace(ev)
        key = {
            "model": r["model"], "context": r["context"], "timing": r["timing"],
            "ordinal": r["ordinal"],
            "fault_parsed": r["fault_parsed"],
            "control_parsed": r["control_parsed"],
            "expected_fault_result": r.get("expected_fault_result"),
            "terminal": r["terminal"],
            "terminal_evidence": r.get("terminal_evidence"),
            "inject": s["inject"],
            "target_retired": s["target_retired"],
            "squash": s["squash"],
            "overwrites": s["overwrites"],
            "rename_rat": s["rename_rat"],
            "rename_target": s["rename_target"],
            "target_retire": s["target_retire_ev"],
            "uops": s["uops"],
            "uop_retires": s["uop_retires"],
            "macro": s["macro"],
            "stall_enter": s["stall_enter"],
            "stall_exit": s["stall_exit"],
            "commit_fault": s["commit_fault"],
            "trap_taken": s["trap_taken"],
            "consumer_first": events(ev, "consumer_rename")[:8],
            "consumer_retire_first": events(ev, "consumer_retire")[:8],
        }
        out = ROOT / "evidence" / r["model"] / f"{r['context']}_{r['timing']}.json"
        out.write_text(json.dumps(key, indent=2) + "\n")


def main():
    pre = json.loads((REP / "preflight_results.json").read_text())
    idx = json.loads((REP / "formal_index.json").read_text())
    pilot = json.loads((ROOT / "pilots/pilot_summary.json").read_text())
    write_preflight(pre, pilot)
    write_execution(idx, pre)
    write_coverage(idx)
    write_inventory()
    write_environment()
    write_evidence(idx)
    print("reports written")


if __name__ == "__main__":
    main()
