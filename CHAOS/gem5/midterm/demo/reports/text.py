"""Terminal rendering (Chinese + English terms, CJK-aware tables)."""
import json
import unicodedata
from pathlib import Path

from catalog import catalog, units, overview_stats

C = {"reset": "\033[0m", "bold": "\033[1m", "cyan": "\033[36m",
     "green": "\033[32m", "red": "\033[31m", "yellow": "\033[33m",
     "dim": "\033[2m", "magic": "\033[35m"}
USE_COLOR = True


def set_color(flag):
    global USE_COLOR
    USE_COLOR = bool(flag)


def col(name, text):
    if not USE_COLOR or name not in C:
        return str(text)
    return C[name] + str(text) + C["reset"]


def dwidth(s):
    w = 0
    for ch in str(s):
        w += 2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1
    return w


def _pad(s, width, align="l"):
    s = str(s)
    gap = max(0, width - dwidth(s))
    if align == "r":
        return " " * gap + s
    if align == "c":
        return " " * (gap // 2) + s + " " * (gap - gap // 2)
    return s + " " * gap


def table(headers, rows, aligns=None):
    aligns = aligns or ["l"] * len(headers)
    cols = [[str(h) for h in headers]]
    for r in rows:
        cols.append([str(v) for v in r])
    widths = [max(dwidth(row[i]) for row in cols) for i in range(len(headers))]
    out = []
    out.append("  ".join(_pad(h, widths[i], aligns[i])
                         for i, h in enumerate(headers)))
    out.append("-" * (sum(widths) + 2 * (len(widths) - 1)))
    for r in rows:
        out.append("  ".join(_pad(v, widths[i], aligns[i])
                             for i, v in enumerate(r)))
    return "\n".join(out)


def hr(ch="=", width=70):
    return ch * width


def title(text, width=70):
    line = hr("=", width)
    pad = max(0, (width - dwidth(text)) // 2)
    return "%s\n%s%s\n%s" % (line, " " * pad, col("bold", text), line)


def render_overview(extra=None):
    s = overview_stats()
    out = [title("CPU-SDC 微架构故障注入与分析平台")]
    kv = [("处理器架构", "ARM (AArch64)"), ("处理器模型", "O3 乱序"),
          ("仿真平台", "gem5"), ("支持微架构单元", s["units"]),
          ("故障模式数量", s["models"]),
          ("已实现模型数量", s["implemented"]),
          ("已验证注入模型", s["verified_injection"]),
          ("已验证传播模型", s["verified_propagation"]),
          ("已复现 SDC 模型", s["sdc_reproduced"]),
          ("规划实验工况（历史阶段）", s["planned_cases"])]
    if extra:
        kv.extend(extra)
    out.append(table(["项目", "数值"], kv))
    out.append("")
    out.append(col("dim", "说明：故障模式目录由当前 gem5 源码与真实回归证据生成；"
                       "1200 个规划工况不等同于已完成实验。"))
    return "\n".join(out)


def render_units():
    rows = []
    models = catalog()
    for u in units():
        ms = [m for m in models if m["unit"] == u["unit"]]
        rows.append([u["unit"], u["unit_name"],
                     len(ms),
                     sum(1 for m in ms if m["verified_injection"]),
                     u["structure"]])
    return title("支持的微架构单元") + "\n" + table(
        ["单元", "名称", "模型数", "已注入验证", "微架构结构"], rows)


def render_models(unit=None):
    models = catalog()
    if unit:
        models = [m for m in models if m["unit"].lower() == unit.lower()]
    rows = []
    for m in models:
        rows.append([m["unit"], m["model_id"], m["name_cn"],
                     m["fault_type"], m["verification_status"],
                     m["linked_case"] or "-"])
    head = "故障模式库" + (" (单元 %s)" % unit if unit else "")
    return title(head, 100) + "\n" + table(
        ["单元", "模型", "故障名称", "故障类型", "验证状态", "演示案例"], rows)


def render_model_detail(m):
    kv = [("微架构单元", "%s — %s" % (m["unit"], m["unit_name"])),
          ("故障模型编号", m["model_id"]),
          ("故障模型名称", "%s (%s)" % (m["name_cn"], m["model_name"])),
          ("故障类型", m["fault_type"]),
          ("故障作用位置", m["fault_location"]),
          ("对应微架构结构", m["microarch_structure"]),
          ("故障语义", m["semantics"]),
          ("注入参数", m["injection_params"]),
          ("激活条件", m["activation_condition"]),
          ("注入时机", m["timing"]),
          ("预期首个错误", m["expected_first_error"]),
          ("预期传播路径", m["expected_propagation"]),
          ("预期影响", m["expected_impact"]),
          ("可观测遥测字段", m["telemetry_fields"]),
          ("注入判定依据", m["injection_evidence"]),
          ("传播判定依据", m["propagation_evidence"]),
          ("源码位置", m["source_path"]),
          ("配置方式", m["config_method"]),
          ("实现状态", "已实现" if m["implemented"] else "未实现"),
          ("验证状态", m["verification_status"]),
          ("关联演示案例", m["linked_case"] or "未关联"),
          ("关联原始证据", m["linked_evidence"] or "无")]
    return title("故障模式详情") + "\n" + table(["项目", "内容"], kv)


def load_session(session_dir):
    session_dir = Path(session_dir)
    out = {}
    for name in ("manifest", "telemetry", "propagation", "comparison",
                 "verdict"):
        p = session_dir / (name + ".json")
        out[name] = json.loads(p.read_text()) if p.exists() else None
    return out


def _fmt(v):
    if v is None:
        return "N/A"
    if isinstance(v, bool):
        return "是" if v else "否"
    if isinstance(v, int):
        return "%d (0x%x)" % (v, v)
    return str(v)


def _primary(sess):
    v = sess.get("verdict") or {}
    return v.get("primary_phase") or "inject-1"


def _obs_rows(sess):
    prop = sess["propagation"]["phases"]
    primary = _primary(sess)
    chain = prop[primary]
    facts = chain["facts"]
    comp = sess["comparison"] or {}
    base = (comp.get("baseline") or {}).get("value")
    inj = (comp.get("inject") or [{}])[0].get("value")
    unit = chain.get("unit")
    steps = chain["steps"]
    rows = []

    def add(name, before, after):
        if before in (None, "-", "N/A") or after in (None, "-", "N/A"):
            changed = "—"
        else:
            changed = "—" if str(before) == str(after) else "变化"
        rows.append([name, before if before is not None else "N/A",
                     after if after is not None else "N/A", changed])

    if unit == "IEX":
        s1 = steps[0]["fields"] if steps else []
        f = dict(s1)
        add("指令PC", "-", _fmt(facts.get("pc")))
        add("指令语义", "add", "add（结果被篡改）")
        add("源操作数", "-", "a=%s b=%s" % (f.get("源操作数 a", "N/A"),
                                         f.get("源操作数 b", "N/A")))
        add("目标寄存器", "-",
            "X%s / P%s" % (facts.get("wb_arch", "N/A"),
                           facts.get("wb_phys", "N/A")))
        add("计算结果", _fmt(facts.get("before")), _fmt(facts.get("after")))
        add("下游指令", "-", "seq=%s PC=%s" % (
            facts.get("consumer_seq", "N/A"), _fmt(facts.get("consumer_pc"))))
        add("下游结果", "-", _fmt(facts.get("consumer_value")))
        add("提交状态", "-",
            "已提交" if facts.get("consumer_committed") else "未确认")
    elif unit == "IDU":
        add("指令PC", "-", _fmt(facts.get("pc")))
        add("指令语义", "add (AddXSReg)",
            "%s（实际 %s）" % (facts.get("decoded_leaf", "N/A"),
                              facts.get("actual_leaf", "N/A")))
        add("源寄存器", "-", "X%s, X%s" % (facts.get("rn", "N/A"),
                                         facts.get("rm", "N/A")))
        add("目标寄存器", "-", "X%s / P%s" % (
            facts.get("retired_arch", facts.get("dst0_arch", "N/A")),
            facts.get("retired_phys", facts.get("dst0_phys", "N/A"))))
        add("提交值", "-", _fmt(facts.get("retired_value")))
        add("下游消费指令", "-", "seq=%s PC=%s" % (
            facts.get("consumer_seq", "N/A"), _fmt(facts.get("consumer_pc"))))
        add("下游消费值", "-", _fmt(facts.get("consumer_src_value")))
    elif unit == "mmu-final":
        add("目标 VA", "-", facts.get("va"))
        add("翻译 PA", facts.get("pa_normal") or "N/A",
            facts.get("pa_after") or facts.get("pa_before"))
        add("访存请求 PA", "-", facts.get("pa_consumed"))
        add("读取数据", "N/A", "N/A")
        add("写回寄存器字段", "-", facts.get("writeback_field") or "N/A")
        add("提交状态", "-", "已提交" if facts.get("commit_event_id")
            else "未确认")
    add("最终程序输出", _fmt(base), _fmt(inj))
    return rows


def render_telemetry(session_dir, verbose=False):
    sess = load_session(session_dir)
    if not sess.get("telemetry"):
        return "未找到遥测结果：%s" % session_dir
    rows = _obs_rows(sess)
    out = [title("遥测数据对比")]
    out.append(table(["观测项目", "正常执行", "故障执行", "变化情况"], rows))
    primary = _primary(sess)
    ph = sess["telemetry"]["phases"][primary]
    out.append("")
    out.append(table(["采集项", "值"], [
        ("实际注入次数", ph["injection"]["actual_injection_count"]),
        ("故障激活", ph["injection"]["activated"]),
        ("程序正常结束", ph["program"]["normal_exit"]),
        ("运行期间报警", ph["program"]["alarm"] or "无"),
        ("仿真器异常", ", ".join(ph["program"]["simulator_anomalies"]) or "无"),
        ("监测范围", ph["program"]["monitor_scope"]),
        ("证据完整性", ph["evidence"]["evidence_complete"]),
        ("原始证据", ph["evidence"]["run_dir"]),
    ]))
    if verbose:
        out.append("")
        out.append(col("dim", "--- 全部原始遥测字段 (inject facts) ---"))
        facts = sess["propagation"]["phases"][primary]["facts"]
        out.append(json.dumps(facts, indent=2, ensure_ascii=False,
                              default=str))
        out.append(col("dim", "--- 证据路径 ---"))
        out.append(json.dumps(sess["manifest"]["phases"], indent=2,
                              ensure_ascii=False, default=str))
    return "\n".join(out)


LEVEL_COLOR = {"DIRECT": "green", "CORRELATED": "cyan",
               "INFERRED": "yellow", "MISSING": "red"}


def render_propagation(session_dir, verbose=False):
    sess = load_session(session_dir)
    if not sess.get("propagation"):
        return "未找到传播路径：%s" % session_dir
    primary = _primary(sess)
    chain = sess["propagation"]["phases"][primary]
    out = [title("故障传播路径 (%s)" % primary)]
    for i, st in enumerate(chain["steps"]):
        lvl = st["level"]
        out.append("[%d] %s  %s" % (
            st["step"], col("bold", st["title"]),
            col(LEVEL_COLOR.get(lvl, "dim"), "[%s]" % lvl)))
        fields = st["fields"]
        show = fields if verbose else fields[:6]
        for k, v in show:
            out.append("      %-16s %s" % (str(k) + ":", v))
        if not verbose:
            out.append(col("dim", "      来源: %s" % st["source"]))
        else:
            out.append(col("dim", "      来源: %s  事件: %s" % (
                st["source"], st["event_ids"])))
        if i < len(chain["steps"]) - 1:
            out.append("         |")
            out.append("         v")
    prop = chain["propagation"]
    out.append("")
    out.append(table(["传播判定", "结果"], [
        ("故障已注入", prop.get("injected")),
        ("故障已激活", prop.get("activated")),
        ("传播到架构状态", prop.get("to_arch")),
        ("传播到最终输出", prop.get("to_output")),
        ("错误被掩盖", prop.get("masked")),
        ("掩盖原因", prop.get("masked_reason") or "-"),
    ]))
    return "\n".join(out)


def render_compare(session_dir):
    sess = load_session(session_dir)
    comp = sess.get("comparison")
    if not comp:
        return "未找到比较结果：%s" % session_dir
    ref = comp["reference"]
    rows = [["独立正确参考", _fmt(ref.get("value")),
             ref.get("hex") or "-", ref.get("description")]]
    for name in ("baseline", "control"):
        o = comp.get(name) or {}
        rows.append([{"baseline": "无故障基线", "control": "对照实验"}[name],
                     _fmt(o.get("value")), o.get("hex") or "-",
                     "注入次数=%s" % o.get("injection_count", "N/A")])
    for v in comp.get("inject", []):
        rows.append(["故障注入(%s)" % v["phase"], _fmt(v.get("value")),
                     v.get("hex") or "-", "报警=%s" % (v.get("alarm") or "无")])
    out = [title("正确结果与错误结果比较")]
    out.append(table(["实验", "结果", "十六进制", "说明"], rows))
    out.append("")
    checks = [(k, v) for k, v in comp.get("checks", {}).items()
              if isinstance(v, bool)] + [
        (k, all(v) if isinstance(v, list) and v else v)
        for k, v in comp.get("checks", {}).items() if isinstance(v, list)]
    out.append(table(["一致性检查", "结果"],
                     [(k, "通过" if v else "未通过") for k, v in checks]))
    out.append("")
    out.append("数值差异: %s" % comp.get("delta"))
    return "\n".join(out)


def render_verdict(session_dir):
    sess = load_session(session_dir)
    v = sess.get("verdict")
    if not v:
        return "未找到判定结果：%s" % session_dir
    primary = _primary(sess)
    chain = sess["propagation"]["phases"][primary]
    prop = chain["propagation"]
    facts = chain["facts"]
    comp = sess["comparison"] or {}
    ph = sess["telemetry"]["phases"][primary]
    prog = ph["program"]
    rows = [
        ("故障是否实际注入", "是" if facts.get("injected") else "否"),
        ("故障是否成功激活", "是" if prop.get("activated") else "否"),
        ("错误是否发生传播", "是" if prop.get("propagated") else "否"),
        ("程序是否正常结束", "是" if prog.get("normal_exit") else "否"),
        ("模拟器是否正常运行", "是" if not prog.get("simulator_anomalies")
         else "否: " + ", ".join(prog["simulator_anomalies"])),
    ]
    out = [title("实验结果判定 (SDC 自动分类)")]
    out.append(table(["判定检查项", "结果"], rows))
    out.append("")
    out.append(table(["结果项", "数值"], [
        ("正参考结果", _fmt(comp.get("reference", {}).get("value"))),
        ("无故障基线结果", _fmt((comp.get("baseline") or {}).get("value"))),
        ("对照实验结果", _fmt((comp.get("control") or {}).get("value"))),
        ("故障注入结果", _fmt((comp.get("inject") or [{}])[0].get("value"))),
        ("结果差异", str(comp.get("delta", {}).get("baseline_to_inject"))),
        ("运行期间是否报警", prog.get("alarm") or "否"),
        ("报警监测范围", prog.get("monitor_scope")),
        ("证据是否完整", "是" if ph["evidence"].get("evidence_complete")
         else "否"),
    ]))
    kind = v.get("classification")
    kc = {"SDC": "red", "MASKED": "green", "DETECTED": "yellow"}.get(
        kind, "cyan")
    out.append("")
    out.append(col("bold", "最终分类: ") + col(kc, kind))
    out.append("判定规则: %s" % v.get("priority_rule", ""))
    out.append("判定理由:")
    for r in v.get("reasons", []):
        out.append("  - %s" % r)
    pr = v.get("per_run") or []
    if pr:
        out.append("")
        out.append(table(["注入阶段", "独立分类", "数值验证", "判定规则"], [
            (r.get("phase"), r.get("classification"),
             ("PASS" if r.get("numeric_consistent") else
              ("N/A" if r.get("numeric_consistent") is None else "FAIL")),
             r.get("priority_rule"))
            for r in pr]))
    st = v.get("repeat_stats") or {}
    if st:
        out.append("")
        out.append(table(["复现统计", "值"], [
            ("基线可信度", st.get("baseline_trust")),
            ("对照可信度", st.get("control_trust")),
            ("共享配置一致性", st.get("config_consistency")),
            ("计划重复次数", st.get("planned_repeats")),
            ("实际执行次数", st.get("executed_repeats")),
            ("实际完成次数", st.get("completed_repeats")),
            ("有效实验次数", st.get("valid_experiments")),
            ("无效实验次数", st.get("invalid_experiments")),
            ("缺失轮次", st.get("missing_repeats")),
            ("额外轮次", st.get("extra_repeats")),
            ("SDC 复现次数", st.get("sdc_count")),
            ("SDC 复现比例(对计划)", st.get("sdc_ratio_planned")),
            ("完整重复验证", st.get("full_repeat_validation")),
        ]))
    return "\n".join(out)


from cases import CASES, ORDER


def render_cases():
    rows = []
    for cid in ORDER:
        c = CASES[cid]
        rows.append([cid, c["title"], "13 单元故障模式库",
                     "%s %s" % (c["unit"], c["model"]),
                     c["workload"], c["expected_kind"],
                     "3" if c["repeats"] == 3 else "1"])
    return title("可演示案例") + "\n" + table(
        ["案例", "说明", "来源", "单元/模型", "工作负载", "预期分类", "重复次数"],
        rows)


def render_results(sessions):
    """sessions: list of summary row dicts."""
    rows = []
    for s in sessions:
        rows.append([s["case_id"], s["unit"], s["model"],
                     s["injection_count"], s["propagated"],
                     s["normal_exit"], s["alarm"] or "-",
                     s["verdict"], s.get("inject_values") or s.get("inject_value")])
    out = [title("典型故障模式复现结果", 90)]
    out.append(table(["案例", "单元", "模型", "注入次数", "传播", "正常结束",
                      "报警", "最终分类", "注入结果"], rows))
    total = len(sessions)
    inj = sum(1 for s in sessions if s["injection_count"] > 0)
    act = sum(1 for s in sessions if s["activated"])
    prop = sum(1 for s in sessions if s["propagated"])
    kinds = {}
    for s in sessions:
        kinds[s["verdict"]] = kinds.get(s["verdict"], 0) + 1
    out.append("")
    # distinguish session/mode/case/run counts from per-case summary rows
    p = _json_or
    import json as _json
    from pathlib import Path as _P
    sess_stats = []
    for s in sessions:
        rd = _P(s.get("run_dir") or "")
        rv = _json_or(rd / "repeat_verdicts.json", None)
        if rv and rv.get("repeat_stats"):
            sess_stats.append(rv["repeat_stats"])
    if sess_stats:
        agg = lambda k: sum((x.get(k) or 0) for x in sess_stats)
        out.append(table(["实验次数区分", "计数", "说明"], [
            ("演示案例(会话)数量", len(sessions), "每个案例为一个会话"),
            ("模式数量", len({(s["unit"], s["model"]) for s in sessions}),
             "按单元/模型去重"),
            ("基线运行次数", len(sessions), "每个会话 1 次 baseline"),
            ("对照运行次数", len(sessions), "每个会话 1 次 control"),
            ("计划注入尝试次数", agg("planned_repeats"), "各会话 repeats 之和"),
            ("实际执行注入次数", agg("executed_repeats"), "实际存在 inject-N"),
            ("有效实验次数", agg("valid_experiments"), "单次验收有效"),
            ("无效实验次数", agg("invalid_experiments"), "异常/不完整"),
            ("产生 SDC 次数", agg("sdc_count"), "按次独立统计"),
            ("Masked 次数", agg("masked_count"), "按次独立统计"),
            ("Detected 次数", agg("detected_count"), "按次独立统计"),
            ("模拟器异常次数", agg("simulator_error_count"), "按次独立统计"),
            ("证据不足(INCONCLUSIVE)次数", agg("inconclusive_count"),
             "按次独立统计"),
        ]))
        out.append("")
    out.append(table(["统计项", "计数", "分母/说明"], [
        ("案例运行总数", total, "已完成的分析会话"),
        ("注入命中", inj, "总数=%d; 命中率=%s" % (
            total, "%.1f%%" % (100.0 * inj / total) if total else "N/A")),
        ("故障激活", act, "总数=%d" % total),
        ("错误传播", prop, "总数=%d; 传播率=%s" % (
            total, "%.1f%%" % (100.0 * prop / total) if total else "N/A")),
        ("SDC", kinds.get("SDC", 0), "总数=%d" % total),
        ("Masked", kinds.get("MASKED", 0), "总数=%d" % total),
        ("Detected", kinds.get("DETECTED", 0), "总数=%d" % total),
        ("Crash", kinds.get("CRASH", 0), "总数=%d" % total),
        ("Hang", kinds.get("HANG", 0), "总数=%d" % total),
        ("证据不足/其他", total - sum(kinds.get(k, 0) for k in
                                 ("SDC", "MASKED", "DETECTED", "CRASH", "HANG")),
         "总数=%d" % total),
    ]))
    return "\n".join(out)


def render_smoke(rows, title_text="13 个微架构单元注入能力验证"):
    out = [title(title_text, 88)]
    out.append(table(["单元", "模型", "对照注入次数", "实际注入次数",
                      "运行状态", "证据状态"],
                     [[r["unit"], r["model"], r["control_inject"],
                       r["inject_inject"], r["run_status"],
                       r["evidence_status"]] for r in rows]))
    return "\n".join(out)


def render_job_header(case, run_meta, phases_status):
    out = [title("故障注入配置")]
    out.append(table(["项目", "内容"], [
        ("目标微架构单元", case["unit"]),
        ("故障模型", "%s::%s" % (case["unit"], case["model"])),
        ("工作负载", case["workload"]),
        ("平台", case["platform"]),
        ("目标地址", hex(run_meta.get("target_addr", 0))),
        ("ordinal", run_meta.get("ordinal")),
        ("注入参数", json.dumps(case.get("params") or {},
                            ensure_ascii=False)),
        ("随机种子", run_meta.get("seed")),
    ]))
    out.append("")
    for line in phases_status:
        out.append(line)
    return "\n".join(out)


def _json_or(path, default):
    try:
        return json.loads(Path(path).read_text())
    except (OSError, ValueError):
        return default


def render_numeric(session_dir):
    session_dir = Path(session_dir)
    num = _json_or(session_dir / "numeric_verification.json", None)
    if num is None:
        return "未找到数值传播验证结果：%s" % session_dir
    out = [title("数值传播一致性验证")]
    for ph, rec in (num.get("phases") or {}).items():
        if len(num.get("phases") or {}) > 1:
            out.append(col("bold", "[%s]" % ph))
        kv = [
            ("正常中间结果", _fmt(rec.get("normal_intermediate"))),
            ("实际故障中间结果", _fmt(rec.get("faulty_intermediate"))),
            ("独立推导正常输出", _fmt(rec.get("expected_normal_output"))),
            ("独立推导故障输出", _fmt(rec.get("expected_faulty_output"))),
            ("程序实际输出", _fmt(rec.get("observed_output"))),
            ("观测路径", rec.get("observed_path") or "N/A"),
            ("数值传播一致性",
             "PASS" if rec.get("consistent") else
             ("N/A" if rec.get("verifiable") is False else "FAIL")),
            ("传播关联证据等级", rec.get("evidence_level") or "N/A"),
        ]
        if rec.get("addend") is not None:
            kv.append(("下游计算语义", "+%s (级别 %s)" % (
                rec.get("addend"), rec.get("addend_level"))))
        if rec.get("effective_pa"):
            kv.append(("有效物理地址", rec.get("effective_pa")))
        if rec.get("value_loaded") is not None:
            kv.append(("读取数据(静态布局推导)",
                       "%s (级别 %s)" % (rec.get("value_loaded"),
                                         rec.get("data_value_level"))))
        kv.append(("缺失证据", "; ".join(rec.get("missing_evidence") or [])
                   or "无"))
        kv.append(("冲突", "; ".join(rec.get("conflicts") or []) or "无"))
        out.append(table(["项目", "值"], kv))
        if rec.get("steps"):
            out.append(table(["步骤", "等级", "计算/公式", "结果"],
                             [(s.get("name"), s.get("level"),
                               s.get("formula"), s.get("result"))
                              for s in rec.get("steps")]))
        out.append("")
    return "\n".join(out)


def render_repeats(session_dir):
    session_dir = Path(session_dir)
    rv = _json_or(session_dir / "repeat_verdicts.json", None)
    if rv is None:
        return "未找到逐次复现结果：%s" % session_dir
    tele = _json_or(session_dir / "telemetry.json", {}) or {}
    prop = _json_or(session_dir / "propagation.json", {}) or {}
    num = _json_or(session_dir / "numeric_verification.json", {}) or {}
    sv = _json_or(session_dir / "session_verdict.json", {}) or {}
    st = rv.get("repeat_stats") or sv.get("repeat_stats") or {}
    shared = sv.get("shared") or {}
    rows = []
    for r in rv.get("runs") or []:
        ph = r.get("phase")
        if r.get("present") is False:
            rows.append([ph, "MISSING", "MISSING", "MISSING", "N/A",
                         "无", r.get("classification")])
            continue
        tp = ((tele.get("phases") or {}).get(ph) or {})
        inj = "PASS" if (tp.get("injection") or {}).get("actual_injection_count", 0) == 1 else "FAIL"
        act = "PASS" if (tp.get("injection") or {}).get("activated") else "FAIL"
        pr = ((prop.get("phases") or {}).get(ph) or {}).get("propagation") or {}
        ptxt = "PASS" if pr.get("propagated") or pr.get("masked") else "FAIL"
        nrec = (num.get("phases") or {}).get(ph) or {}
        nv = ("PASS" if nrec.get("consistent") else
              ("N/A" if nrec.get("verifiable") is False else "FAIL"))
        alarm = ((tp.get("program") or {}).get("alarm")) or "无"
        rows.append([ph, inj, act, ptxt, nv, alarm,
                     r.get("classification")])
    out = [title("典型 SDC 重复复现结果")]
    out.append(table(["轮次", "注入", "激活", "传播", "数值验证", "报警",
                      "最终分类"], rows))
    out.append("")
    out.append(table(["共享阶段状态", "结果"], [
        ("基线可信度", shared.get("baseline_trust") or
         st.get("baseline_trust")),
        ("对照可信度", shared.get("control_trust") or
         st.get("control_trust")),
        ("共享配置一致性", shared.get("shared_config_consistency")),
        ("原始证据完整性", st.get("evidence_integrity")),
    ]))
    out.append("")
    out.append(table(["统计项", "值"], [
        ("计划重复次数", st.get("planned_repeats")),
        ("实际启动次数", st.get("started_repeats")),
        ("实际执行次数", st.get("executed_repeats")),
        ("实际完成次数", st.get("completed_repeats")),
        ("有效实验次数", st.get("valid_experiments")),
        ("无效实验次数", st.get("invalid_experiments")),
        ("缺失轮次", st.get("missing_repeats")),
        ("额外轮次", st.get("extra_repeats")),
        ("SDC 复现次数", st.get("sdc_count")),
        ("SDC 复现比例(对计划)", st.get("sdc_ratio_planned")),
        ("SDC 占有效实验比例",
         ("%d/%d" % (st.get("sdc_count", 0),
                     st.get("valid_experiments", 0))
          if st.get("valid_experiments") else "N/A")),
        ("完整重复验证", st.get("full_repeat_validation")),
        ("证据完整性", st.get("evidence_integrity")),
        ("会话最终分类", rv.get("session_classification")),
    ]))
    reasons = sv.get("reasons") or []
    if reasons:
        out.append("")
        out.append(col("bold", "判定说明:"))
        for rsn in reasons[:10]:
            out.append("  - %s" % rsn)
    return "\n".join(out)


def render_consistency(session_dir):
    session_dir = Path(session_dir)
    cc = _json_or(session_dir / "config_consistency.json", None)
    ei = _json_or(session_dir / "evidence_integrity.json", None)
    if cc is None and ei is None:
        return "未找到配置一致性结果：%s" % session_dir
    out = [title("配置与原始证据一致性核查")]
    if cc is not None:
        out.append("配置一致性: %s (冲突数 %d)" % (
            "PASS" if cc.get("consistent") else "FAIL",
            len(cc.get("conflicts") or [])))
        if cc.get("conflicts"):
            out.append(table(["阶段", "检查项", "预期", "实际", "来源"],
                             [(c.get("phase"), c.get("name"),
                               str(c.get("expected"))[:40],
                               str(c.get("actual"))[:40], c.get("source"))
                              for c in cc["conflicts"][:20]]))
    if ei is not None:
        out.append("")
        out.append(table(["原始证据完整性", "值"], [
            ("清单存在", ei.get("manifest_present")),
            ("状态", ei.get("status")),
            ("已校验文件数", ei.get("verified_files")),
            ("不一致文件数", len(ei.get("mismatches") or [])),
        ]))
        if ei.get("mismatches"):
            out.append(table(["阶段", "文件", "预期SHA256", "实际SHA256"],
                             [(m.get("phase"), m.get("file"),
                               str(m.get("expected_sha256"))[:16],
                               str(m.get("actual_sha256"))[:16])
                              for m in ei["mismatches"]]))
    return "\n".join(out)
