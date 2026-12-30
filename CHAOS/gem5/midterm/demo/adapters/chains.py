"""Build per-unit causal chains with explicit evidence levels.

Levels used in every step:
  DIRECT      - linked by an explicit ID/register/address/transaction field
  CORRELATED  - clear association but no direct propagation identifier
  INFERRED    - inferred from ordering/context
  MISSING     - required evidence is absent
"""
from pathlib import Path

LEVELS = ("DIRECT", "CORRELATED", "INFERRED", "MISSING")


def _h(v):
    if v is None:
        return "N/A"
    if isinstance(v, int):
        return hex(v)
    return str(v)


def _src(snap, row):
    if not row:
        return "N/A"
    fname = Path(snap.get("trace_path") or "").name
    line = row.get("_line")
    return fname if line is None else "%s:%s" % (fname, line)


def _step(n, title, level, fields, source="N/A", event_ids=None, summary="",
          data_level=None, relation_level=None):
    return dict(step=n, title=title, level=level, fields=fields,
                source=source, event_ids=event_ids or [], summary=summary,
                data_level=data_level or level,
                relation_level=relation_level or level)


def _find(rows, pred):
    return [r for r in rows if pred(r)]


def _parents(row):
    p = row.get("parent_event_ids")
    if isinstance(p, list):
        return p
    return [p] if p not in (None, "", 0, "0") else []


def _no_injection(snap):
    return dict(
        steps=[_step(1, "故障注入", "MISSING",
                     [("结果", "未观察到故障注入事件"),
                      ("实际注入次数", 0)], summary="未注入")],
        facts=dict(injected=False, activation=False, injected_count=0),
        propagation=dict(injected=False, activated=False, propagated=False,
                         to_arch=False, to_output=False, masked=False,
                         masked_reason=None, levels=[]),
    )


# ---------------------------------------------------------------- IEX
def _iex_chain(snap):
    rows = snap["rows"]
    steps = []
    if not snap["inject_events"]:
        return _no_injection(snap)
    inj = snap["inject_events"][0]
    iid = inj.get("event_id")
    def val(x):
        return int(x, 16) if isinstance(x, str) and str(x).startswith("0x") else x
    normal, faulty = val(inj.get("normal")), val(inj.get("faulty"))
    seq = inj.get("seq")
    tick = inj.get("tick")
    facts = dict(injected=True, injected_count=snap["inject_count"],
                 injection_event_id=iid, tick=tick, pc=val(inj.get("pc")),
                 seq=seq, ordinal=inj.get("eligible_ordinal"),
                 fault_type="result_fault", site=inj.get("site"),
                 before=normal, after=faulty,
                 bit_diff=(bin(normal ^ faulty).count("1")
                           if isinstance(normal, int) and
                           isinstance(faulty, int) else None),
                 value_diff=(faulty - normal
                             if isinstance(normal, int) and
                             isinstance(faulty, int) else None))
    steps.append(_step(
        1, "故障注入", "DIRECT",
        [("Tick", tick), ("PC", val(inj.get("pc"))), ("seq", seq),
         ("事件ID", iid), ("注入位置", inj.get("site")),
         ("源操作数 a", inj.get("a")), ("源操作数 b", inj.get("b")),
         ("正常结果", _h(normal)), ("故障结果", _h(faulty))],
        _src(snap, inj), [iid], "整数运算结果被篡改"))
    # writeback / reg_write with fault value
    wb = None
    for r in rows:
        if r.get("event") in ("reg_write", "writeback"):
            dests = r.get("dests") or []
            if r.get("event") == "reg_write" and iid in _parents(r) and \
                    r.get("new") == inj.get("faulty"):
                wb = r
                break
            for d in dests:
                if d.get("producer_seq") == seq and \
                        d.get("value") == inj.get("faulty"):
                    wb = r
    if wb is not None:
        arch = wb.get("arch", (wb.get("dests") or [{}])[0].get("arch"))
        phys = wb.get("phys", (wb.get("dests") or [{}])[0].get("phys"))
        facts.update(wb_event_id=wb.get("event_id"), wb_arch=arch,
                     wb_phys=phys)
        steps.append(_step(
            2, "错误结果写回寄存器", "DIRECT",
            [("事件ID", wb.get("event_id")), ("Tick", wb.get("tick")),
             ("架构寄存器", "X%s" % arch if arch is not None else "N/A"),
             ("物理寄存器", "P%s" % phys if phys is not None else "N/A"),
             ("写入值", inj.get("faulty"))],
            _src(snap, wb), [wb.get("event_id")],
            "错误结果进入物理寄存器"))
    else:
        steps.append(_step(2, "错误结果写回寄存器", "MISSING",
                           [("结果", "未找到写回事件")]))
    # downstream consumer: exec_begin with src phys == target phys and value faulty
    cons = None
    for r in rows:
        if r.get("event") == "inst_exec_begin" and r.get("seq") != seq:
            for s in r.get("srcs") or []:
                if s.get("producer_seq") == seq and \
                        s.get("value") == inj.get("faulty"):
                    cons = r
                    break
        if cons:
            break
    if cons is not None:
        facts.update(consumer_event_id=cons.get("event_id"),
                     consumer_seq=cons.get("seq"), consumer_pc=val(cons.get("pc")))
        # its writeback / commit destination value
        cseq = cons.get("seq")
        cwb = next((r for r in rows if r.get("event") == "writeback"
                    and r.get("seq") == cseq), None)
        cval = None
        if cwb:
            cval = (cwb.get("dests") or [{}])[0].get("value")
        ccommit = next((r for r in rows if r.get("event") == "commit"
                        and r.get("seq") == cseq), None)
        facts["consumer_value"] = cval
        steps.append(_step(
            3, "下游指令消费", "DIRECT",
            [("事件ID", cons.get("event_id")), ("seq", cseq),
             ("PC", val(cons.get("pc"))),
             ("消费源寄存器", "P%s" % facts.get("wb_phys")),
             ("消费值", inj.get("faulty")),
             ("下游结果", cval)],
            _src(snap, cons), [cons.get("event_id")],
            "下游指令读取被破坏的寄存器值"))
        commit = next((r for r in rows if r.get("event") == "commit"
                       and r.get("seq") == seq), None)
        if commit is not None:
            steps.append(_step(
                4, "架构提交", "DIRECT",
                [("事件ID", commit.get("event_id")),
                 ("Tick", commit.get("tick")), ("seq", seq),
                 ("提交目的值", (commit.get("dests") or [{}])[0].get("value"))],
                _src(snap, commit), [commit.get("event_id")],
                "错误值随指令提交进入架构状态"))
        if commit is not None and ccommit is not None:
            steps.append(_step(
                5, "下游结果提交", "DIRECT",
                [("事件ID", ccommit.get("event_id")),
                 ("Tick", ccommit.get("tick")), ("seq", cseq),
                 ("提交目的值", cval)],
                _src(snap, ccommit), [ccommit.get("event_id")],
                "下游计算结果提交"))
        facts.update(target_committed=commit is not None,
                     consumer_committed=ccommit is not None)
    else:
        steps.append(_step(3, "下游指令消费", "MISSING",
                           [("结果", "无消费者读取错误值")]))
        facts.update(consumer_committed=False)
    # final output (value only here; comparison is at case level)
    out = snap["output"]
    if out.get("stdout_value") is not None:
        steps.append(_step(
            6, "最终程序输出", "CORRELATED",
            [("程序输出", out.get("stdout_hex") or out.get("stdout_value")),
             ("输出通道", out.get("source"))],
            "stdout/" + (out.get("source") or "log"), [],
            "程序正常结束并输出结果（数据为直接观测；与中间错误的因果由"
            "工作负载语义关联）",
            data_level="DIRECT", relation_level="CORRELATED"))
    prop = dict(
        injected=True, activated=True,
        propagated=bool(facts.get("consumer_event_id")),
        to_arch=bool(facts.get("target_committed", True)),
        to_output=out.get("stdout_value") is not None,
        masked=False, masked_reason=None,
        levels=[s["level"] for s in steps],
    )
    return dict(steps=steps, facts=facts, propagation=prop)


# ---------------------------------------------------------------- IDU
def _idu_chain(snap):
    rows = snap["rows"]
    steps = []
    if not snap["inject_events"]:
        return _no_injection(snap)
    inj = snap["inject_events"][0]
    iid = inj.get("event_id")
    parent = next((r for r in rows if r.get("event_id") ==
                   inj.get("parent_event_id") and r.get("type") == "eligible"), {})
    ordinal = parent.get("ordinal")
    seq_rows = _find(rows, lambda r: r.get("type") == "inst_built"
                     and r.get("parent_event_id") == iid)
    seq = seq_rows[0].get("seq") if seq_rows else None
    qual = _find(rows, lambda r: r.get("type") == "eligible_qualified"
                 and r.get("seq") == seq)
    waw = _find(rows, lambda r: r.get("type") == "overwrite_waw"
                and r.get("overwrite_arch") == inj.get("rd"))
    facts = dict(injected=True, injected_count=snap["inject_count"],
                 injection_event_id=iid, tick=inj.get("tick"),
                 pc=inj.get("pc"), seq=seq, ordinal=ordinal,
                 fault_type="decode_substitute",
                 site="decodeAddSub: AddXSReg -> SubXSReg",
                 rd=inj.get("rd"), rn=inj.get("rn"), rm=inj.get("rm"),
                 normal_leaf=inj.get("normal_leaf"),
                 decoded_leaf=inj.get("decoded_leaf"),
                 actual_leaf=inj.get("actual_leaf"))
    steps.append(_step(
        1, "指令译码故障注入", "DIRECT",
        [("Tick", inj.get("tick")), ("PC", _h(inj.get("pc"))),
         ("ordinal", ordinal), ("事件ID", iid),
         ("正常译码指令", inj.get("normal_leaf")),
         ("错误译码对象", inj.get("decoded_leaf")),
         ("故障实际语义", inj.get("actual_leaf")),
         ("架构目的寄存器", "X%s" % inj.get("rd")),
         ("源寄存器", "X%s, X%s" % (inj.get("rn"), inj.get("rm")))],
        _src(snap, inj), [iid],
        "ADD 被错误译码为 SUB"))
    rt = next((r for r in rows if r.get("type") == "rename_target"
               and r.get("parent_event_id") == iid), None)
    if rt is not None:
        facts.update(rename_event_id=rt.get("event_id"),
                     dst0_arch=rt.get("dst0_arch"),
                     dst0_phys=rt.get("dst0_phys"))
        steps.append(_step(
            2, "指令构建与重命名", "DIRECT",
            [("事件ID", rt.get("event_id")), ("seq", rt.get("seq")),
             ("目的寄存器", "X%s (P%s)" % (rt.get("dst0_arch"),
                                        rt.get("dst0_phys"))),
             ("源 X%s" % rt.get("src0_arch"),
              rt.get("src0_value") if rt.get("src0_value") else "待读取"),
             ("源 X%s" % rt.get("src1_arch"),
              rt.get("src1_value") if rt.get("src1_value") else "待读取")],
            _src(snap, rt), [rt.get("event_id")],
            "错误译码的指令进入重命名"))
    else:
        steps.append(_step(2, "指令构建与重命名", "MISSING",
                           [("结果", "未找到 rename_target 事件")]))
    retired = next((r for r in rows if r.get("type") == "eligible_retired"
                    and r.get("eligible_ordinal") == ordinal
                    and r.get("retired") is True), None)
    retire = next((r for r in rows if r.get("type") == "retire"
                   and r.get("seq") == seq and r.get("is_target") is True), None)
    if retired is not None:
        facts.update(retired_event_id=retired.get("event_id"),
                     retired_value=retired.get("dst0_value"),
                     retired_arch=retired.get("dst0_arch"),
                     retired_phys=retired.get("dst0_phys"))
        src_desc = ", ".join(
            "X%s=%s" % (retired.get("src%d_arch" % i),
                        retired.get("src%d_value" % i))
            for i in range(int(retired.get("num_src") or 0)))
        steps.append(_step(
            3, "错误结果写回/提交", "DIRECT",
            [("事件ID", retired.get("event_id")),
             ("Tick", retired.get("tick")), ("seq", seq),
             ("源操作数", src_desc or "N/A"),
             ("目的寄存器", "X%s (P%s)" % (retired.get("dst0_arch"),
                                        retired.get("dst0_phys"))),
             ("提交值", retired.get("dst0_value"))],
            _src(snap, retired), [retired.get("event_id")],
            "错误译码的指令提交了错误结果"))
    elif waw:
        facts["masked_reason"] = "result_overwritten_waw"
        steps.append(_step(3, "错误结果被覆盖", "DIRECT",
                           [("WAW 事件", waw[0].get("event_id")),
                            ("架构寄存器", "X%s" % waw[0].get("overwrite_arch"))],
                           _src(snap, waw[0]), [waw[0].get("event_id")],
                           "错误结果随后被新的写入覆盖"))
    else:
        facts["masked_reason"] = "injected_instance_squashed_or_uncommitted"
        steps.append(_step(
            3, "疑为 squash/未提交（传播中止）", "DIRECT",
            [("seq", seq),
             ("qualified", bool(qual)),
             ("说明", "注入的动态指令实例未提交，无 retire/consumer 事件")],
            _src(snap, seq_rows[0] if seq_rows else None),
            [r.get("event_id") for r in seq_rows],
            "错误指令被 squash 或未提交，传播中止"))
    cons_ren = _find(rows, lambda r: r.get("type") == "consumer_rename"
                     and r.get("taint_parent_event") == iid)
    cons_ret = _find(rows, lambda r: r.get("type") == "consumer_retire")
    verified_cons = None
    if cons_ren and cons_ret:
        for cr in cons_ret:
            slot = next((i for i in (0, 1)
                         if cr.get("src%d_arch" % i) == inj.get("rd") and
                         cr.get("src%d_value" % i) ==
                         facts.get("retired_value")), None)
            if slot is not None:
                verified_cons = (cr, slot)
                break
    if verified_cons:
        cr, slot = verified_cons
        rc = next((r for r in cons_ren
                   if r.get("event_id") == cr.get("parent_event_id")), cons_ren[0])
        facts.update(consumer_rename_event_id=rc.get("event_id"),
                     consumer_retire_event_id=cr.get("event_id"),
                     consumer_seq=cr.get("seq"), consumer_pc=cr.get("pc"),
                     consumer_src_value=cr.get("src%d_value" % slot))
        steps.append(_step(
            4, "下游指令消费", "DIRECT",
            [("consumer_rename 事件", rc.get("event_id")),
             ("consumer_retire 事件", cr.get("event_id")),
             ("消费者 seq", cr.get("seq")), ("消费者 PC", _h(cr.get("pc"))),
             ("消费者指令", rc.get("consumer_static")),
             ("消费源寄存器", "X%s (P%s)" % (cr.get("src%d_arch" % slot),
                                          cr.get("src%d_phys" % slot))),
             ("消费值", cr.get("src%d_value" % slot))],
            _src(snap, cr), [rc.get("event_id"), cr.get("event_id")],
            "下游指令读取错误寄存器值并提交"))
        facts["consumer_committed"] = True
    else:
        steps.append(_step(4, "下游指令消费", "MISSING",
                           [("结果", "无经过验证的 consumer_rename -> consumer_retire 链")]))
    out = snap["output"]
    if out.get("stdout_value") is not None:
        steps.append(_step(
            5, "最终程序输出", "CORRELATED",
            [("程序输出", out.get("stdout_hex") or out.get("stdout_value")),
             ("输出通道", out.get("source"))],
            "stdout/" + (out.get("source") or "log"), [],
            "程序正常结束并输出结果（数据为直接观测；与中间错误的因果由"
            "工作负载语义关联）",
            data_level="DIRECT", relation_level="CORRELATED"))
    masked = bool(retired is None) or (
        facts.get("masked_reason") is not None) or (
        verified_cons is None and retired is not None and waw)
    prop = dict(
        injected=True, activated=True,
        propagated=bool(verified_cons),
        to_arch=bool(retired is not None),
        to_output=out.get("stdout_value") is not None,
        masked=masked,
        masked_reason=(facts.get("masked_reason") if masked else None),
        levels=[s["level"] for s in steps],
    )
    facts.update(consumer_committed=bool(verified_cons))
    return dict(steps=steps, facts=facts, propagation=prop)


# ---------------------------------------------------------------- MMU
def _txn_match(row, act):
    for key in ("translation_id", "request_id"):
        if key in row and key in act and str(row.get(key)) != str(act.get(key)):
            return False
    return True


def _mmu_chain(snap):
    rows = snap["rows"]
    steps = []
    acts = [r for r in rows if r.get("kind") == "mmu_fault_activate"]
    if not acts:
        return _no_injection(snap)
    act = acts[0]
    fid = act.get("fault_id")
    aid = act.get("event_id")
    facts = dict(injected=True, injected_count=len(acts), fault_id=fid,
                 injection_event_id=aid, tick=act.get("tick"),
                 va=act.get("va"), pa_before=act.get("pa"),
                 fault_model=act.get("fault_model"),
                 ordinal=act.get("eligible_ordinal"),
                 seq=act.get("dyn_inst_seq"),
                 fault_type="pa_xor", site=act.get("fault_site"))
    steps.append(_step(
        1, "地址翻译故障注入", "DIRECT",
        [("Tick", act.get("tick")), ("事件ID", aid), ("fault_id", fid),
         ("目标 VA", act.get("va")), ("错误 PA", act.get("pa")),
         ("故障模型", act.get("fault_model")),
         ("eligible ordinal", act.get("eligible_ordinal")),
         ("动态指令 seq", act.get("dyn_inst_seq"))],
        _src(snap, act), [aid], "翻译结果物理地址被篡改"))
    cr = next((r for r in rows if r.get("kind") == "translation_result"
               and r.get("parent_event_id") == aid and
               r.get("result_corrupted") == "1" and _txn_match(r, act)),
              None)
    if cr is None:
        cr = next((r for r in rows if r.get("kind") == "translation_result"
                   and r.get("fault_id") == fid and
                   r.get("result_corrupted") == "1" and _txn_match(r, act)),
                  None)
    if cr is not None:
        facts.update(translation_event_id=cr.get("event_id"),
                     pa_after=cr.get("pa"))
        steps.append(_step(
            2, "翻译结果地址变化", "DIRECT",
            [("事件ID", cr.get("event_id")), ("Tick", cr.get("tick")),
             ("VA", cr.get("va")), ("错误 PA", cr.get("pa")),
             ("result_corrupted", cr.get("result_corrupted"))],
            _src(snap, cr), [cr.get("event_id")],
            "翻译返回了错误物理地址"))
    req = None
    if cr is not None:
        req = next((r for r in rows if r.get("kind") == "lsu_request"
                    and r.get("parent_event_id") == cr.get("event_id")
                    and _txn_match(r, act)), None)
    if req is not None:
        facts.update(request_event_id=req.get("event_id"))
    # clean retry (masked path)
    clean = None
    if cr is not None:
        clean = next((r for r in rows if r.get("kind") == "translation_result"
                      and r.get("va") == act.get("va") and
                      r.get("result_corrupted") != "1" and
                      (int(r.get("tick", "0")) > int(cr.get("tick", "0")))
                      and _txn_match(r, act)
                      and r.get("fault_id") in (fid, "0", "", None)), None)
    resp = None
    if req is not None:
        resp = next((r for r in rows if r.get("kind") == "memory_response"
                     and r.get("parent_event_id") == req.get("event_id")
                     and _txn_match(r, act)), None)
    if resp is not None and resp.get("result_consumed") == "1":
        facts.update(response_event_id=resp.get("event_id"),
                     pa_consumed=resp.get("pa"))
        steps.append(_step(
            3, "访存请求访问错误位置", "DIRECT",
            [("lsu_request 事件", req.get("event_id")),
             ("memory_response 事件", resp.get("event_id")),
             ("PA", resp.get("pa")),
             ("result_consumed", resp.get("result_consumed"))],
            _src(snap, resp), [req.get("event_id"), resp.get("event_id")],
            "访存请求使用错误物理地址读取数据"))
        wb = next((r for r in rows if r.get("kind") == "rf_writeback"
                   and r.get("parent_event_id") == resp.get("event_id")
                   and _txn_match(r, act)), None)
        if wb is not None:
            facts.update(writeback_event_id=wb.get("event_id"),
                         writeback_field=wb.get("field"))
            steps.append(_step(
                4, "错误数据写回寄存器", "DIRECT",
                [("事件ID", wb.get("event_id")), ("Tick", wb.get("tick")),
                 ("dyn_inst_seq", wb.get("dyn_inst_seq")),
                 ("寄存器字段", wb.get("field")),
                 ("result_consumed", wb.get("result_consumed"))],
                _src(snap, wb), [wb.get("event_id")],
                "错误内存数据写回物理寄存器"))
            commit = next((r for r in rows if r.get("kind") == "commit"
                           and r.get("parent_event_id") == wb.get("event_id")
                           and r.get("result_consumed") == "1"), None)
            if commit is not None:
                facts.update(commit_event_id=commit.get("event_id"))
                steps.append(_step(
                    5, "架构提交", "DIRECT",
                    [("事件ID", commit.get("event_id")),
                     ("Tick", commit.get("tick")),
                     ("dyn_inst_seq", commit.get("dyn_inst_seq")),
                     ("result_consumed", commit.get("result_consumed"))],
                    _src(snap, commit), [commit.get("event_id")],
                    "错误结果随 load 提交进入架构状态"))
        if wb is None:
            steps.append(_step(
                4, "错误数据写回寄存器", "MISSING",
                [("结果", "memory_response 已消费但缺少 rf_writeback 事件")]))
        cons = next((r for r in rows if r.get("kind") == "consumer"
                     and r.get("result_consumed") == "1"), None)
        if cons is not None:
            facts.update(consumer_event_id=cons.get("event_id"),
                         consumer_seq=cons.get("dyn_inst_seq"),
                         consumer_field=cons.get("field"))
            ccommit = next((r for r in rows if r.get("kind") == "commit"
                            and r.get("parent_event_id") ==
                            (facts.get("writeback_event_id") or "") and
                            r.get("dyn_inst_seq") == cons.get("dyn_inst_seq")),
                           None)
            if ccommit is None:
                ccommit = next((r for r in rows if r.get("kind") == "commit"
                                and r.get("dyn_inst_seq") ==
                                cons.get("dyn_inst_seq") and
                                r.get("result_consumed") == "1"), None)
            if ccommit is not None:
                facts.update(consumer_commit_event_id=ccommit.get("event_id"))
            steps.append(_step(
                6, "下游指令消费", "DIRECT",
                [("事件ID", cons.get("event_id")),
                 ("Tick", cons.get("tick")),
                 ("dyn_inst_seq", cons.get("dyn_inst_seq")),
                 ("关联字段", cons.get("field"))],
                _src(snap, cons), [cons.get("event_id")],
                "下游计算指令消费错误寄存器数据"))
    elif clean is not None:
        facts.update(clean_retry_event_id=clean.get("event_id"),
                     clean_pa=clean.get("pa"))
        steps.append(_step(
            3, "错误被干净重试覆盖（传播中止）", "DIRECT",
            [("错误翻译事件", cr.get("event_id") if cr else "N/A"),
             ("重试翻译事件", clean.get("event_id")),
             ("重试 Tick", clean.get("tick")),
             ("重试 PA", clean.get("pa")),
             ("result_corrupted", clean.get("result_corrupted"))],
            _src(snap, clean), [clean.get("event_id")],
            "后续翻译重试返回正确 PA，覆盖错误结果"))
        facts["masked_reason"] = "clean_retry_overwrote_fault_result"
    out = snap["output"]
    if out.get("stdout_value") is not None:
        steps.append(_step(
            len(steps) + 1, "最终程序输出", "CORRELATED",
            [("程序输出", out.get("stdout_hex") or out.get("stdout_value")),
             ("退出原因", out.get("exit_cause")),
             ("来源", out.get("source"))],
            "system.terminal/MMU_PROBE", [],
            "程序/模拟器正常结束并输出结果（数据为直接观测；与中间错误的"
            "因果由工作负载静态数据布局与算术语义关联）",
            data_level="DIRECT", relation_level="CORRELATED"))
    summary = next((r for r in rows if r.get("kind") == "mmu_fault_summary"), {})
    consumed = summary.get("result_consumed") == "1" or \
        facts.get("response_event_id") is not None
    propagated = (consumed and facts.get("consumer_event_id") is not None
                  and facts.get("writeback_event_id") is not None)
    masked = (not consumed) and (facts.get("clean_retry_event_id") is not None
                                 or summary.get("outcome") ==
                                 "activated_not_consumed")
    prop = dict(
        injected=True, activated=True, propagated=propagated,
        to_arch=bool(facts.get("commit_event_id")),
        to_output=out.get("stdout_value") is not None,
        masked=masked,
        masked_reason=summary.get("masked_reason") if masked else None,
        levels=[s["level"] for s in steps],
    )
    facts.update(summary_outcome=summary.get("outcome"),
                 summary_masked_reason=summary.get("masked_reason"))
    return dict(steps=steps, facts=facts, propagation=prop)


# ---------------------------------------------------------------- generic
def _generic_chain(snap):
    rows = snap["rows"]
    inj = snap["inject_events"]
    if not inj:
        return _no_injection(snap)
    first = inj[0]
    if snap["unit"] == "lsu":
        fields = [("注入次数", len(inj)), ("日志行", first.get("_text"))]
        eid = first.get("_line")
        pc = None
    else:
        eid = first.get("event_id", first.get("EventID", first.get("eid")))
        fields = [("注入次数", len(inj)), ("事件ID", eid)]
        for k in ("tick", "Tick", "pc", "PC", "seq", "Seq", "fault_id"):
            if k in first:
                fields.append((k, first.get(k)))
        pc = first.get("pc", first.get("PC"))
    out = snap["output"]
    if out.get("stdout_value") is not None:
        fields_out = [("程序输出", out.get("stdout_hex"))]
    steps = [
        _step(1, "故障注入", "DIRECT", fields, _src(snap, first), [eid],
              "检测到该单元注入事件（具体传播链未在本轮建立）"),
        _step(2, "微架构状态变化/传播", "MISSING",
              [("结果", "该单元未实现统一传播链适配器")]),
    ]
    facts = dict(injected=True, injected_count=len(inj),
                 injection_event_id=eid, tick=first.get("tick", first.get("Tick")),
                 pc=pc, fault_type="unit_specific",
                 site=snap.get("unit"))
    if out.get("stdout_value") is not None:
        steps.append(_step(3, "最终程序输出", "CORRELATED", fields_out,
                           "stdout", [], "程序输出",
                           data_level="DIRECT", relation_level="CORRELATED"))
    prop = dict(injected=True, activated=True, propagated=False,
                to_arch=False, to_output=out.get("stdout_value") is not None,
                masked=False, masked_reason=None,
                levels=[s["level"] for s in steps])
    return dict(steps=steps, facts=facts, propagation=prop)


def unit_chain(snap):
    unit = snap["unit"]
    if unit == "IEX":
        return _iex_chain(snap)
    if unit == "IDU":
        return _idu_chain(snap)
    if unit == "mmu-final":
        return _mmu_chain(snap)
    return _generic_chain(snap)


def telemetry_fields(snap):
    """Flat telemetry values derived from a snapshot (section 7 fields)."""
    out = snap["output"]
    return {
        "injected": snap["inject_count"] > 0,
        "injected_count": snap["inject_count"],
        "activation": snap["activation"],
        "stdout_value": out.get("stdout_value"),
        "stdout_hex": out.get("stdout_hex"),
        "normal_exit": out.get("normal_exit"),
        "exit_cause": out.get("exit_cause"),
        "exit_code": out.get("exit_code"),
        "alarm": out.get("alarm"),
        "anomalies": snap["anomalies"],
        "sim_seconds": snap["stats"].get("simSeconds"),
        "num_cycles": snap["stats"].get("numCycles"),
        "trace_rows": len(snap["rows"]),
    }
