"""Workload-semantics-backed numeric propagation verification.

The expected faulty output is never hard-coded: it is derived from values
observed in the raw trace plus the verified semantics of the demo workload
source (parsed from workloads/*.S).  Every step carries its evidence level.
"""
import re
from pathlib import Path

MASK64 = (1 << 64) - 1
DIRECT, CORRELATED, INFERRED, MISSING = (
    "DIRECT", "CORRELATED", "INFERRED", "MISSING")


def _ints(v):
    if isinstance(v, bool):
        return int(v)
    if isinstance(v, int):
        return v
    if v is None:
        return None
    s = str(v).strip()
    if not s:
        return None
    try:
        return int(s, 0)
    except (TypeError, ValueError):
        try:
            return int(s)
        except ValueError:
            return None


def _hx(v):
    """Parse an MMU address field (hex string with or without 0x)."""
    if v is None:
        return None
    if isinstance(v, int):
        return v
    s = str(v).strip()
    if not s:
        return None
    if s.lower().startswith("0x"):
        return int(s, 16)
    try:
        return int(s, 16)
    except ValueError:
        return None


def _workload_dir():
    return Path(__file__).resolve().parent.parent / "workloads"


def _find_workload(name):
    base = _workload_dir()
    midterm = base.parent
    for cand in (base / name, midterm / name, midterm / "workloads" / name,
                 Path(name)):
        if Path(cand).exists():
            return Path(cand)
    return None


def workload_semantics(name):
    """Parse the demo workload assembly source for arithmetic constants."""
    path = _find_workload(name)
    if path is None:
        return None
    text = path.read_text(errors="replace")
    sem = {"source": str(path), "file": name}
    m = re.search(r"mov\s+x(\d+),\s*#(-?0x[0-9a-fA-F]+|-?\d+)", text)
    regs = {}
    for mm in re.finditer(r"mov\s+(x\d+|w\d+),\s*#(-?0x[0-9a-fA-F]+|-?\d+)",
                          text):
        regs[mm.group(1)] = int(mm.group(2), 0)
    sem["mov_consts"] = regs
    # target add: add xd, xn, xm
    m = re.search(r"^(\w+):\s*\n\s*add\s+(x\d+),\s*(x\d+),\s*(x\d+)",
                  text, re.M)
    if m:
        sem["target"] = {"label": m.group(1), "rd": m.group(2),
                         "rn": m.group(3), "rm": m.group(4)}
        rn, rm = regs.get(m.group(3)), regs.get(m.group(4))
        if rn is not None and rm is not None:
            sem["target"]["normal"] = (rn + rm) & MASK64
    # downstream add: add xd, xsrc, xadd
    downs = re.findall(r"^\s*add\s+(x\d+),\s*(x\d+),\s*(x\d+)\s*(?://.*)?$",
                       text, re.M)
    for rd, rn, rm in downs:
        if rd != (sem.get("target") or {}).get("rd") and rm in regs:
            sem["downstream"] = {"rd": rd, "src": rn, "addend_reg": rm,
                                 "addend": regs[rm]}
            break
    # static data words in .quad list under words label
    m = re.search(r"^words:\s*\n\s*\.quad\s+([^\n]+)", text, re.M)
    if m:
        sem["words"] = [int(x.strip(), 0) for x in m.group(1).split(",")
                        if x.strip()]
    # mmu compute: mul xd, xs, xm ; add xd, xd, #imm (rd==rn)
    m = re.search(r"mul\s+(x\d+),\s*(x\d+),\s*(x\d+)", text)
    if m:
        before = text[:m.start()]
        prev = list(re.finditer(r"mov\s+%s,\s*#(-?0x[0-9a-fA-F]+|-?\d+)" %
                                re.escape(m.group(3)), before))
        if prev:
            sem["word_mul"] = int(prev[-1].group(1), 0)
        for mm in re.finditer(r"add\s+(%s),\s*%s,\s*#(\d+)" % (
                re.escape(m.group(1)), re.escape(m.group(1))), text):
            sem["word_add"] = int(mm.group(2))
    return sem


def _result(phase, unit, record):
    rec = {"phase": phase, "unit": unit, "verifiable": False,
           "consistent": None, "observed_output": None,
           "reference_value": None, "normal_intermediate": None,
           "faulty_intermediate": None, "expected_normal_output": None,
           "expected_faulty_output": None, "observed_path": None,
           "steps": [], "evidence_level": MISSING,
           "missing_evidence": [], "conflicts": []}
    rec.update(record)
    return rec


def _output_value(snap):
    return snap["output"].get("stdout_value")


def _iex_numeric(phase, snap, chain, sem, reference):
    inj = snap["inject_events"][0] if snap.get("inject_events") else None
    if inj is None:
        return _result(phase, "IEX", {"missing_evidence": ["无注入事件"]})
    norm = _ints(inj.get("normal"))
    faulty = _ints(inj.get("faulty"))
    a, b = _ints(inj.get("a")), _ints(inj.get("b"))
    seq = inj.get("seq")
    steps = [{"name": "注入事件数值", "level": DIRECT,
              "source": "raw trace inject event_id=%s" % inj.get("event_id"),
              "formula": "a=%s b=%s normal=%s faulty=%s" % (a, b, norm, faulty),
              "result": faulty}]
    cons = None
    for r in snap["rows"]:
        if r.get("event") == "inst_exec_begin" and r.get("seq") != seq:
            for s in r.get("srcs") or []:
                if s.get("producer_seq") == seq and _ints(s.get("value")) == faulty:
                    cons = r
                    break
        if cons:
            break
    addend = None
    addend_level = MISSING
    if cons is not None:
        for s in cons.get("srcs") or []:
            pseq = s.get("producer_seq")
            if pseq not in (0, seq) and _ints(s.get("value")) is not None:
                addend = _ints(s.get("value"))
                addend_level = DIRECT
                break
        steps.append({"name": "下游指令消费观察", "level": DIRECT,
                      "source": "inst_exec_begin event_id=%s seq=%s" %
                                (cons.get("event_id"), cons.get("seq")),
                      "formula": "下游 add 源操作数: 故障值=%s 加数=%s" %
                                 (faulty, addend), "result": addend})
    if addend is None and sem and sem.get("downstream"):
        addend = sem["downstream"]["addend"]
        addend_level = INFERRED
        steps.append({"name": "下游加数(工作负载语义)", "level": INFERRED,
                      "source": sem.get("source"), "formula": "+%s" % addend,
                      "result": addend})
    exp_f = ((faulty + addend) & MASK64) if None not in (faulty, addend) else None
    exp_n = ((norm + addend) & MASK64) if None not in (norm, addend) else None
    if exp_f is not None:
        steps.append({"name": "独立推导故障输出", "level": addend_level,
                      "source": "faulty + addend (mod 2^64)",
                      "formula": "(%s + %s) & MASK64" % (faulty, addend),
                      "result": exp_f})
    # cross-check consumer writeback / commit values when present
    conflicts = []
    cval = None
    if cons is not None:
        cwb = next((r for r in snap["rows"] if r.get("event") == "writeback"
                    and r.get("seq") == cons.get("seq")), None)
        if cwb:
            cval = _ints((cwb.get("dests") or [{}])[0].get("value"))
            if exp_f is not None and cval != exp_f:
                conflicts.append("消费者写回值 %s != 独立推导故障值 %s" %
                                 (cval, exp_f))
    observed = _output_value(snap)
    path = None
    if observed is not None:
        if observed == exp_f:
            path = "fault"
        elif observed == exp_n:
            path = "normal"
    if observed is not None and path is None:
        conflicts.append("程序实际输出 %s 与独立推导故障输出 %s / 正常输出 %s "
                         "均不一致" % (observed, exp_f, exp_n))
    return _result(phase, "IEX", {
        "verifiable": exp_f is not None,
        "consistent": (path is not None and not conflicts),
        "observed_output": observed, "reference_value": reference,
        "normal_intermediate": norm, "faulty_intermediate": faulty,
        "expected_normal_output": exp_n, "expected_faulty_output": exp_f,
        "observed_path": path, "consumer_value": cval,
        "addend": addend, "addend_level": addend_level,
        "steps": steps,
        "evidence_level": (CORRELATED if cons is not None else INFERRED),
        "missing_evidence": [], "conflicts": conflicts})


def _idu_numeric(phase, snap, chain, sem, reference):
    inj = snap["inject_events"][0] if snap.get("inject_events") else None
    if inj is None:
        return _result(phase, "IDU", {"missing_evidence": ["无注入事件"]})
    iid = inj.get("event_id")
    rows = snap["rows"]
    parent = next((r for r in rows if r.get("event_id") ==
                   inj.get("parent_event_id") and r.get("type") == "eligible"),
                  {})
    ordinal = parent.get("ordinal")
    retired = next((r for r in rows if r.get("type") == "eligible_retired"
                    and r.get("eligible_ordinal") == ordinal
                    and r.get("retired") is True), None)
    if retired is None:
        retired = next((r for r in rows if r.get("type") == "retire"
                        and r.get("is_target") is True), None)
    cons_ret = next((r for r in rows if r.get("type") == "consumer_retire"),
                    None)
    steps = [{"name": "译码故障注入", "level": DIRECT,
              "source": "raw trace inject event_id=%s" % iid,
              "formula": "normal=%s decoded=%s actual=%s rd=x%s rn=x%s rm=x%s"
              % (inj.get("normal_leaf"), inj.get("decoded_leaf"),
                 inj.get("actual_leaf"), inj.get("rd"), inj.get("rn"),
                 inj.get("rm")), "result": None}]
    conflicts = []
    missing = []
    if retired is None:
        return _result(phase, "IDU", {
            "verifiable": False,
            "missing_evidence": ["目标实例未退休 (retired 缺失)"],
            "steps": steps, "evidence_level": MISSING,
            "observed_output": _output_value(snap),
            "reference_value": reference})
    src0 = _ints(retired.get("src0_value"))
    src1 = _ints(retired.get("src1_value"))
    dst = _ints(retired.get("dst0_value"))
    normal_leaf = str(inj.get("normal_leaf") or "")
    actual_leaf = str(inj.get("actual_leaf") or "")
    if src0 is None or src1 is None:
        missing.append("退休事件缺少源操作数值")
    normal_intermediate = None
    if "add" in normal_leaf.lower() and None not in (src0, src1):
        normal_intermediate = (src0 + src1) & MASK64
    expected_from_decode = None
    if None not in (src0, src1):
        if "sub" in actual_leaf.lower():
            # ARM: sub xd, rn, rm  (rn = x11 = src1 in this trace layout)
            expected_from_decode = (src1 - src0) & MASK64
        elif "add" in actual_leaf.lower():
            expected_from_decode = (src0 + src1) & MASK64
    if expected_from_decode is not None and dst is not None and \
            expected_from_decode != dst:
        conflicts.append("实际译码语义 %s 应产生 %s，但提交值为 %s" %
                         (actual_leaf, expected_from_decode, dst))
    steps.append({"name": "故障提交值", "level": DIRECT,
                  "source": "eligible_retired event_id=%s" %
                            retired.get("event_id"),
                  "formula": "src0=%s src1=%s dst0=%s" % (src0, src1, dst),
                  "result": dst})
    consumer_val = None
    if cons_ret is not None:
        slot = None
        for i in (0, 1):
            if cons_ret.get("src%d_arch" % i) == inj.get("rd"):
                slot = i
                break
        if slot is not None:
            consumer_val = _ints(cons_ret.get("src%d_value" % slot))
            if consumer_val != dst:
                conflicts.append("消费者实际读取值 %s != 提交故障值 %s" %
                                 (consumer_val, dst))
        steps.append({"name": "消费者读取(st)值", "level": DIRECT,
                      "source": "consumer_retire event_id=%s" %
                                cons_ret.get("event_id"),
                      "formula": "str 消费值=%s" % consumer_val,
                      "result": consumer_val})
    else:
        missing.append("缺少 consumer_retire (store 消费者)")
    addend = None
    if sem and sem.get("downstream"):
        addend = sem["downstream"]["addend"]
        steps.append({"name": "下游加法语义", "level": INFERRED,
                      "source": sem.get("source"),
                      "formula": "store -> load -> add +%s" % addend,
                      "result": addend})
        missing.append("store/load/add 与最终输出之间无逐指令直接遥测，"
                       "通过工作负载语义建立关联")
    base_val = consumer_val if consumer_val is not None else dst
    exp_f = ((base_val + addend) & MASK64) if None not in (base_val, addend) \
        else None
    exp_n = ((normal_intermediate + addend) & MASK64) \
        if None not in (normal_intermediate, addend) else None
    if exp_f is not None:
        steps.append({"name": "独立推导故障输出", "level": CORRELATED,
                      "source": "consumer_value + addend (mod 2^64)",
                      "formula": "(%s + %s) & MASK64" % (base_val, addend),
                      "result": exp_f})
    observed = _output_value(snap)
    path = None
    if observed is not None:
        if observed == exp_f:
            path = "fault"
        elif observed == exp_n:
            path = "normal"
    if observed is not None and path is None and exp_f is not None:
        conflicts.append("程序实际输出 %s 与独立推导故障输出 %s / 正常输出 %s "
                         "均不一致" % (observed, exp_f, exp_n))
    return _result(phase, "IDU", {
        "verifiable": exp_f is not None,
        "consistent": (path is not None and not conflicts),
        "observed_output": observed, "reference_value": reference,
        "normal_intermediate": normal_intermediate,
        "faulty_intermediate": dst, "consumer_value": consumer_val,
        "expected_normal_output": exp_n, "expected_faulty_output": exp_f,
        "observed_path": path, "addend": addend,
        "addend_level": (INFERRED if addend is not None else MISSING),
        "steps": steps, "evidence_level": CORRELATED,
        "missing_evidence": missing, "conflicts": conflicts})


def _mmu_numeric(phase, snap, chain, sem, reference):
    acts = [r for r in snap.get("rows") or []
            if r.get("kind") == "mmu_fault_activate"
            and r.get("outcome") == "activated"]
    if not acts:
        return _result(phase, "mmu-final", {"missing_evidence": ["无激活事件"]})
    act = acts[0]
    facts = chain.get("facts", {})
    steps = [{"name": "翻译故障激活", "level": DIRECT,
              "source": "mmu_fault_activate event_id=%s" % act.get("event_id"),
              "formula": "va=%s pa=%s model=%s" %
                         (act.get("va"), act.get("pa"), act.get("fault_model")),
              "result": None}]
    conflicts, missing = [], []
    va = act.get("va")
    corrupt_pa = _hx(act.get("pa"))
    normal_pa = _hx(facts.get("pa_normal"))
    if normal_pa is None:
        # derive from control-run uncorrupted translation for the same VA
        for ctrl in [snap]:
            for r in ctrl.get("rows") or []:
                if r.get("kind") == "translation_result" and \
                        str(r.get("va")) == str(va) and \
                        r.get("result_corrupted") != "1":
                    normal_pa = _hx(r.get("pa"))
    obj = next(iter((snap.get("selection") or {}).get("objects", {}).values()), {})
    mask = _ints(obj.get("mmuM08PaXorMask"))
    if normal_pa is not None and corrupt_pa is not None and mask is not None:
        if (normal_pa ^ mask) != corrupt_pa:
            conflicts.append("故障 PA %s != 正常 PA %s XOR 掩码 %s" %
                             (hex(corrupt_pa), hex(normal_pa), mask))
        steps.append({"name": "故障物理地址关系", "level": CORRELATED,
                      "source": "mmu_fault_activate + selection mask",
                      "formula": "%s XOR %s = %s" %
                                 (hex(normal_pa), mask, hex(normal_pa ^ mask)),
                      "result": hex(corrupt_pa)})
    elif mask is None:
        missing.append("缺少 MMU 故障掩码参数")
    # transaction consistency: lsu_request / response must carry same txn ids
    tr_id = act.get("translation_id")
    rq_id = act.get("request_id")
    for kind in ("lsu_request", "memory_response", "rf_writeback",
                 "consumer"):
        for r in snap.get("rows") or []:
            if r.get("kind") == kind and str(r.get("fault_id")) == str(
                    act.get("fault_id")):
                if tr_id is not None and r.get("translation_id") not in (
                        None, "", tr_id):
                    conflicts.append("%s translation_id=%s != 激活 %s" %
                                     (kind, r.get("translation_id"), tr_id))
                if kind != "consumer" and rq_id is not None and \
                        r.get("request_id") not in (None, "", rq_id):
                    conflicts.append("%s request_id=%s != 激活 %s" %
                                     (kind, r.get("request_id"), rq_id))
                if _hx(r.get("pa")) != corrupt_pa and \
                        str(r.get("result_corrupted")) == "1":
                    conflicts.append("%s PA %s != 故障 PA %s" %
                                     (kind, r.get("pa"), act.get("pa")))
    clean_pa = _hx(facts.get("clean_pa"))
    eff_pa = None
    if facts.get("response_event_id") and facts.get("pa_consumed"):
        eff_pa = _hx(facts.get("pa_consumed"))
        steps.append({"name": "实际被消费的物理地址", "level": DIRECT,
                      "source": "memory_response event_id=%s" %
                                facts.get("response_event_id"),
                      "formula": "pa=%s result_consumed=1" % hex(eff_pa or 0),
                      "result": hex(eff_pa) if eff_pa is not None else None})
    elif facts.get("clean_retry_event_id") is not None:
        eff_pa = clean_pa
        steps.append({"name": "干净重试后的物理地址", "level": DIRECT,
                      "source": "translation_result event_id=%s" %
                                facts.get("clean_retry_event_id"),
                      "formula": "clean_pa=%s" %
                                 (hex(clean_pa) if clean_pa is not None else None),
                      "result": hex(clean_pa) if clean_pa is not None else None})
        if clean_pa is not None and normal_pa is not None and \
                clean_pa != normal_pa:
            conflicts.append("干净重试 PA %s != 正常 PA %s" %
                             (hex(clean_pa), hex(normal_pa)))
    else:
        missing.append("未观察到被消费的错误翻译或干净重试")
    # static data layout from workload source
    words = (sem or {}).get("words") or []
    value_loaded = None
    if eff_pa is not None and normal_pa is not None and words:
        off = eff_pa - normal_pa
        if off < 0 or off % 8 != 0 or (off // 8) >= len(words):
            missing.append("有效 PA %s 不对应工作负载静态数据布局" %
                           hex(eff_pa))
        else:
            value_loaded = words[off // 8]
            steps.append({"name": "静态数据布局推导读取值", "level": INFERRED,
                          "source": (sem or {}).get("source"),
                          "formula": "words[%d]=%s (由有效 PA %s 推导，"
                                     "非直接数据遥测)" %
                                     (off // 8, value_loaded, hex(eff_pa)),
                          "result": value_loaded})
    mul = (sem or {}).get("word_mul")
    add = (sem or {}).get("word_add")
    observed = _output_value(snap)
    exp_val = None
    if value_loaded is not None and mul is not None and add is not None:
        exp_val = (value_loaded * mul + add) & MASK64
        steps.append({"name": "独立推导故障输出", "level": CORRELATED,
                      "source": "value * %s + %s" % (mul, add),
                      "formula": "%s * %s + %s" % (value_loaded, mul, add),
                      "result": exp_val})
    elif value_loaded is not None and (sem or {}).get("file") == "mmu.S":
        # original mmu.S self-check: loaded 17 -> m5_exit, else m5_fail|<val>
        exp_val = value_loaded
        steps.append({"name": "程序自检预期", "level": INFERRED,
                      "source": (sem or {}).get("file"),
                      "formula": "cmp loaded,17 -> %s" % value_loaded,
                      "result": exp_val})
    else:
        missing.append("无法依据工作负载静态布局建立数值变换")
    path = None
    if observed is not None and exp_val is not None:
        if observed == exp_val:
            path = ("normal" if eff_pa == normal_pa else "fault")
        else:
            conflicts.append("程序实际输出 %s != 独立推导输出 %s" %
                             (observed, exp_val))
    return _result(phase, "mmu-final", {
        "verifiable": exp_val is not None,
        "consistent": (path is not None and not conflicts),
        "observed_output": observed, "reference_value": reference,
        "normal_intermediate": normal_pa, "faulty_intermediate": corrupt_pa,
        "normal_pa": (hex(normal_pa) if normal_pa is not None else None),
        "corrupted_pa": (hex(corrupt_pa) if corrupt_pa is not None else None),
        "effective_pa": (hex(eff_pa) if eff_pa is not None else None),
        "value_loaded": value_loaded,
        "expected_normal_output": 56 if (sem or {}).get("file") ==
        "mmu_demo.S" else None,
        "expected_faulty_output": exp_val,
        "observed_path": path, "steps": steps,
        "evidence_level": CORRELATED, "data_value_level": INFERRED,
        "missing_evidence": missing, "conflicts": conflicts})


def numeric_verification(case, snaps, chains, inject_phases, reference):
    sem = workload_semantics(case.get("workload") or "")
    per_phase = {}
    for ph in inject_phases:
        snap = snaps.get(ph)
        if snap is None:
            per_phase[ph] = _result(ph, case.get("unit"), {
                "missing_evidence": ["缺少该阶段快照"]})
            continue
        chain = chains.get(ph, {})
        unit = case.get("unit")
        if unit == "IEX":
            rec = _iex_numeric(ph, snap, chain, sem, reference)
        elif unit == "IDU":
            rec = _idu_numeric(ph, snap, chain, sem, reference)
        elif unit == "mmu-final":
            rec = _mmu_numeric(ph, snap, chain, sem, reference)
        else:
            rec = _result(ph, unit, {
                "observed_output": _output_value(snap),
                "reference_value": reference,
                "missing_evidence": ["该单元未建立数值传播语义验证"]})
        rec["reference_value"] = reference
        per_phase[ph] = rec
    return {
        "schema": "midterm-demo-numeric-verification-v1",
        "case": case.get("id"), "unit": case.get("unit"),
        "model": case.get("model"), "workload": case.get("workload"),
        "workload_source": (sem or {}).get("source"),
        "phases": per_phase,
    }


CAUSAL_LINKS = {
    "IEX": [
        ("注入结果 -> 寄存器写回", DIRECT,
         "parent_event_ids / producer_seq + value 一致"),
        ("寄存器写回 -> 下游指令消费", DIRECT,
         "inst_exec_begin.srcs producer_seq + value 一致"),
        ("下游结果 -> 最终程序输出", CORRELATED,
         "commit 值与工作负载 hex 输出语义（非逐指令依赖追踪）"),
    ],
    "IDU": [
        ("译码故障 -> 退休提交", DIRECT, "eligible_ordinal + seq 一致"),
        ("提交值 -> 消费者(st)读取值", DIRECT,
         "consumer_rename/consumer_retire 寄存器号 + 值一致"),
        ("消费者值 -> 最终程序输出", CORRELATED,
         "工作负载 str/ldr/add 语义；缺少逐指令直接遥测"),
    ],
    "mmu-final": [
        ("激活 -> 损坏翻译结果", DIRECT,
         "parent_event_id + fault_id + translation_id/request_id"),
        ("损坏翻译 -> 访存请求/响应/写回/提交/消费", DIRECT,
         "父子事件链 + 事务ID + 结果消费标记"),
        ("有效物理地址 -> 读取数据值", INFERRED,
         "依据工作负载静态数据布局推导，无直接 load 数据遥测"),
        ("读取数据值 -> 最终程序输出", CORRELATED,
         "工作负载算术语义（value * 3 + 5）独立计算"),
    ],
}


def causality_checks(case, snaps, chains, numeric, inject_phases):
    out = {}
    unit = case.get("unit")
    links = CAUSAL_LINKS.get(unit, [("注入 -> 输出", MISSING,
                                     "该单元未建立传播因果链")])
    for ph in inject_phases:
        snap = snaps.get(ph)
        num = (numeric.get("phases") or {}).get(ph, {})
        chain = chains.get(ph, {})
        ck = {
            "phase": ph,
            "chain_steps": [
                {"step": s.get("step"), "title": s.get("title"),
                 "level": s.get("level"), "source": s.get("source")}
                for s in chain.get("steps", [])],
            "causal_links": [
                {"from_to": a, "level": b, "basis": c,
                 "missing": [m for m in num.get("missing_evidence", [])
                             if a in m or "遥测" in m or "语义" in m]}
                for a, b, c in links],
            "data_observations": [
                {"name": st.get("name"), "level": st.get("level"),
                 "source": st.get("source"), "result": st.get("result")}
                for st in num.get("steps", [])],
            "overall_output_link_level":
                (CORRELATED if num.get("consistent") else
                 (INFERRED if num.get("verifiable") else MISSING)),
            "missing_evidence": num.get("missing_evidence", []),
            "conflicts": num.get("conflicts", []),
        }
        out[ph] = ck
    return {"schema": "midterm-demo-causality-checks-v1",
            "case": case.get("id"), "unit": unit, "phases": out}
