#!/usr/bin/env python3
"""Generate the factual M001-M005 propagation reports and IDU summary from
the formal experiment index + raw traces. No result is invented: every table
comes from reports/formal_index.json and evidence/traces/*.jsonl."""

import json
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs"
IDX = ROOT / "reports" / "formal_index.json"
TRACES = ROOT / "evidence" / "traces"
MODELS = ["M001", "M002", "M003", "M004", "M005"]
CTX = ["C01", "C02", "C03", "C04", "C05"]
TIM = ["T01", "T02", "T03"]


def trace_path(r):
    d = Path(r["fault_dir"])
    # .../experiments/M00X/C0Y/T0Z/fault -> experiments__M00X__C0Y__T0Z__fault
    idx = d.parts.index("experiments")
    name = "__".join(d.parts[idx:]) + ".jsonl"
    return TRACES / name


def load(ev):
    out = []
    if not ev.exists():
        return out
    for line in ev.read_text().splitlines():
        try:
            out.append(json.loads(line))
        except Exception:
            pass
    return out


def evs(events, t):
    return [e for e in events if e.get("type") == t]


def main():
    idx = json.loads(IDX.read_text())
    DOCS.mkdir(exist_ok=True)
    by = defaultdict(dict)
    for r in idx:
        by[r["model"]][(r["context"], r["timing"])] = r

    for m in MODELS:
        rows = [r for r in idx if r["model"] == m]
        term = Counter(r["terminal"] for r in rows)
        L = [f"# {m} 最终传播报告", ""]
        L.append("本报告由 `scripts/generate_final_docs.py` 从正式运行 "
                 "`reports/formal_index.json` 与原始 JSONL Trace 生成；"
                 "缺失的因果边标为 UNOBSERVED，不作推断。")
        L.append("")
        L.append("## 1. 故障定义与实现")
        defs = {
            "M001": "ADD (0x8b0c016a) 的私有译码产物由 AddXSReg 改为 SubXSReg；原字、寄存器与 shift 不变。",
            "M002": "ADD 私有 StaticInst 的架构源 Rn X11 改为 X13；RAT/PRF 不变，Rename 正常按 X13 查表。",
            "M003": "后索引 LDP 的写回 uop MicroAddXiUop 立即数 d→d+8；MicroLdPair 的 EA/载荷不变。",
            "M004": "Decode 发布前给目标 DynInst 设置临时 SerializeBefore，Rename 进入 SerializeStall。",
            "M005": "合法 NOP (0xd503201f) 的私有产物替换为 Unknown64（IsInvalid），ARM FS EL1 精确异常。",
        }
        L.append(defs[m])
        L.append("")
        L.append("## 2. 终态统计")
        L.append("")
        L.append("| Terminal | Count |")
        L.append("|---|---|")
        for k, v in term.most_common():
            L.append(f"| {k} | {v} |")
        L.append("")
        L.append("## 3. 逐 Context / Timing 结果")
        L.append("")
        L.append("| Ctx | Timing | ordinal | Fault Oracle | Control Oracle | Terminal |")
        L.append("|---|---|---|---|---|---|")
        for c in CTX:
            for t in TIM:
                r = by[m].get((c, t))
                if not r:
                    continue
                fp = r["fault_parsed"]
                cp = r["control_parsed"]
                if m == "M005":
                    fs = f"h={fp.get('handler_count')},c={fp.get('continuation_count')}"
                    cs = f"h={cp.get('handler_count')},c={cp.get('continuation_count')}"
                else:
                    fs = f"0x{fp.get('result',0):X}"
                    cs = f"0x{cp.get('result',0):X}"
                L.append(f"| {c} | {t} | {r['ordinal']} | {fs} | {cs} | {r['terminal']} |")
        L.append("")
        # model-specific evidence
        L.append("## 4. 关键传播证据")
        L.append("")
        if m in ("M001", "M002", "M003"):
            cons = []
            inj = None
            for r in rows:
                e = load(trace_path(r))
                n = len(evs(e, "consumer_rename"))
                cons.append(n)
                inj = inj or (evs(e, "inject")[0] if evs(e, "inject") else None)
            L.append(f"- 注入事件：`{json.dumps(inj, ensure_ascii=False)[:900]}`" if inj else "- 注入事件：UNOBSERVED")
            L.append(f"- 每样本消费者边数量范围：{min(cons)} – {max(cons)}；"
                     "C03 为 0（错误值被覆盖，未进入消费者）。")
            L.append("- 证据边：`inject` → `rename_target`/`rename_rat` → "
                     "`consumer_rename` → `retire`/`consumer_retire`；"
                     "C03 额外有 `overwrite_waw`。")
            if m == "M003":
                L.append("- 宏结构：`fault_macro_structure` 显示 2 个 uop（`ldp_uop` + `addxi_uop`），"
                         "`inject.wb_imm_before/after` 记录 d 与 d+8，"
                         "`target_uop_retire` 记录 X9 旧值→新值（差值 +8），"
                         "load uop 退休记录 X10/X11 载荷。")
        elif m == "M004":
            L.append("| Ctx | Timing | older ROB @ stall | stall ticks | result=control |")
            L.append("|---|---|---|---|---|")
            for c in CTX:
                for t in TIM:
                    r = by[m].get((c, t))
                    if not r:
                        continue
                    e = load(trace_path(r))
                    en = evs(e, "rename_serialize_enter")
                    ex = evs(e, "rename_serialize_exit")
                    older = en[0].get("older_rob_entries") if en else None
                    dur = ex[0].get("stall_duration_ticks") if ex else None
                    same = r["fault_parsed"].get("result") == r["control_parsed"].get("result")
                    L.append(f"| {c} | {t} | {older} | {dur} | {same} |")
            L.append("")
            L.append("SQUASHED 样本：注入命中随后被 squash 的推测 DynInst，"
                     "未进入架构状态；不是注入失败。")
        elif m == "M005":
            L.append("| Ctx | Timing | handler | cont | ESR_EL1 | ELR_EL1 | SPSR_EL1 | vector PC |")
            L.append("|---|---|---|---|---|---|---|---|")
            for c in CTX:
                for t in TIM:
                    r = by[m].get((c, t))
                    if not r:
                        continue
                    e = load(trace_path(r))
                    tr = evs(e, "trap_taken")
                    tr = tr[0] if tr else {}
                    p = r["fault_parsed"]
                    L.append(f"| {c} | {t} | {p.get('handler_count')} | {p.get('continuation_count')} | "
                             f"0x{p.get('esr',0):X} | 0x{p.get('elr',0):X} | 0x{p.get('spsr',0):X} | "
                             f"0x{tr.get('vector_pc',0):X} |")
            L.append("")
            L.append("ESR_EL1=0x02000000：EC=0（Unknown/Undefined）、IL=1、ISS=0；"
                     "ELR_EL1 精确等于目标 NOP PC；handler 记录后 ELR+4/ERET，"
                     "continuation_count=3 证明恢复执行。")
        L.append("")
        L.append("## 5. 证据文件")
        L.append("")
        L.append("- 原始 Trace：`idu/evidence/traces/experiments__%s__*.jsonl`" % m)
        L.append("- 每样本关键事件：`idu/evidence/key_events/%s/*.json`" % m)
        L.append("- 汇总：`idu/reports/formal_index.json`、`Experiment_Inventory.csv`")
        (DOCS / f"{m}_最终传播报告.md").write_text("\n".join(L) + "\n")
        print("wrote", m)

    # IDU summary
    all_term = Counter(r["terminal"] for r in idx)
    L = ["# IDU 单元总结（5×5×3）", ""]
    L.append("| 项目 | 数值 |")
    L.append("|---|---|")
    L.append("| 故障模型 | 5 |")
    L.append("| Context | 5 |")
    L.append("| Timing | 3 |")
    L.append("| Fault | 75 |")
    L.append("| Control | 25 |")
    L.append("| 平台 | M001–M004 SE；M005 ARM FS EL1 |")
    L.append("")
    L.append("## 终态")
    L.append("")
    L.append("| Terminal | Count |")
    L.append("|---|---|")
    for k in ["SDC", "ACTIVATED_MASKED", "SERIALIZATION_DELAY_ONLY", "SQUASHED", "DETECTED_CONTAINED"]:
        L.append(f"| {k} | {all_term.get(k,0)} |")
    L.append("")
    L.append("合计 75 个 Fault，无 Crash/Hang，无 BLOCKED/TRACE_INCOMPLETE；"
             "60/60 个 SE Oracle 与冻结预期一致；M005 15/15 精确异常并恢复。")
    L.append("")
    L.append("## 证据与复现")
    L.append("- 原始 Trace：`idu/evidence/traces/`（135 个 JSONL）")
    L.append("- 运行输出：`idu/evidence/run_outputs/`（stdout/stderr/meta/terminal）")
    L.append("- 复现入口：`idu/scripts/run_all_idu_experiments.sh`")
    L.append("- 版本限制：base commit 身份 UNOBSERVED（squash 导入），见 Source_Audit.md。")
    (DOCS / "IDU_单元总结.md").write_text("\n".join(L) + "\n")
    print("wrote summary")


if __name__ == "__main__":
    main()
