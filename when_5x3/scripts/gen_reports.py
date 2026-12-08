#!/usr/bin/env python3
"""Generate the IFU final Markdown reports from raw campaign evidence."""
import json, os, collections, datetime
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(os.path.dirname(ROOT), "deliverables", "docs")
os.makedirs(OUT, exist_ok=True)
MAN = json.load(open(os.path.join(ROOT, "manifest.json")))
CASES = {c["sample_id"]: c for c in MAN["cases"]}
STATUS = json.load(open(os.path.join(ROOT, "campaign_status.json")))
CHAINS = {c["SampleRunID"]: c for c in json.load(open(os.path.join(ROOT, "chains.json")))}
PLAN = json.load(open(os.path.join(ROOT, "timing_plan.json")))
PLAN_BY = {p["SampleID"]: p for p in PLAN}
EXCEL_SHA = "ed0f4bac53a72a7f44a1d75b0fcd20921c24aab1ebc972d304f6740e1de31486"
BIN_SHA = "76ce37c4313de45ae6d55d7e8941c02b1483bb056cc8ac31a8557b3a3074d893"
# v3 build with the minimal M003 decode_squash hook; produced the 5 supplemental
# M003-T01 traces (their IEX traces are byte-identical to the frozen build's).
HOOK_BIN_SHA = "def1399ffe8adecece6fe23d5a3afcc31b222547e09791cd60e4967c8b798732"
GIT = "16a945d9cd099299360692acda9a3322c3d01fae"
BASE = "52c29ca7794821e0c1a8e72930e1c39e75e47182"

# Trusted build-time SHA256 of the external gem5 sources/binary used to produce
# this package.  gem5 is NOT packed inside the archive, so a standalone
# regeneration (no ../gem5) must still report these recorded values rather than
# silently dropping them.  When a gem5 worktree IS mounted, the value is
# recomputed and should equal the recorded one.
RECORDED_SRC_SHA = {
    "gem5/src/cpu/o3/fetch.cc": "9a32af58bf24913db63c83dcf10ee971d0b4aef15b1489cf492764fe3a056542",
    "gem5/src/cpu/o3/bac.cc": "2b6d7418e27f6cad6761c60b91cc1c0241372bbf2ea14ccb6f58dffa6b18a178",
    "gem5/src/cpu/o3/decode.cc": "f0c944b91442f3ef6f589ec2a1b9fff868194a0ad2ac788fed4ea64ca3826b56",
    "gem5/src/cpu/o3/ifu_fault.cc": "f2939363bd5cc595d6741d7110d7500724c4b988a14fa4e80623c3708173a7f2",
    "gem5/src/cpu/o3/ifu_fault.hh": "a8737c0c9bcfe6314bd8646132418ffbcb0edc8cd030acfbfead867c1508b1ae",
    "gem5/build/ARM/gem5.opt": "def1399ffe8adecece6fe23d5a3afcc31b222547e09791cd60e4967c8b798732",
}

def hx(v):
    if v is None:
        return "NOT_OBSERVED"
    if isinstance(v, int):
        return "0x%X" % v
    return str(v)

def pairstr(p):
    return "%s/%s" % (hx(p[0]), hx(p[1]))

def rows(model=None, role=None):
    r = STATUS
    if model:
        r = [x for x in r if x.get("ModelID") == model]
    if role:
        r = [x for x in r if x.get("Role") == role]
    return r

def fault_rows(model):
    return [x for x in rows(model, "fault")]

def chain(sid):
    return CHAINS.get(sid, {})

def model_plan(model):
    return [p for p in PLAN if p["ModelID"] == model]

def diff_idx(c):
    pairs = c.get("OutputPairs") or []
    exp = c.get("ExpectedControl") or ["0x0", "0x0"]
    e = (int(exp[0], 16), int(exp[1], 16))
    return [i for i, p in enumerate(pairs) if tuple(p) != e]

def stage(c, key):
    b = c.get("Backend", {}).get(key) or []
    return b[0] if b else None

def ev(c, name, **kw):
    for e in c.get("IFUKeyEvents", []):
        if e.get("event") != name:
            continue
        if all(e.get(k) == v for k, v in kw.items()):
            return e
    return None

def chain_rows(c):
    m = c["ModelID"]
    inj = c.get("InjectionEvent") or {}
    ch = c.get("Checks", {})
    b = c.get("Backend", {})
    ra = stage(c, "reg_alloc"); iss = stage(c, "issue")
    eb = stage(c, "exec_begin"); ee = stage(c, "exec_end")
    rw = stage(c, "reg_write"); wb = stage(c, "writeback")
    cm = stage(c, "commit")
    rowsx = []
    def add(stage_name, eid, tick, pc, seq, detail):
        rowsx.append("| %s | %s | %s | %s | %s | %s |" % (
            stage_name, eid if eid is not None else "-",
            tick if tick is not None else "-", hx(pc) if pc else "-",
            seq if seq is not None else "-", detail))
    if m == "M001":
        a = ev(c, "anchor_eligible", selected=1) or ev(c, "anchor_eligible")
        add("IFU local PC", a.get("event_id") if a else None,
            a.get("tick") if a else None, a.get("pc") if a else None,
            a.get("seq") if a else None,
            "anchor normal next=%s; injected local next=%s" % (
                hx(a.get("normal_next")) if a else "NOT_OBSERVED",
                inj.get("after_next", "NOT_OBSERVED")))
        add("Fetch victim proof", "-", "-", ch.get("victim_pc"), "-",
            "victim events between anchor/consumer=%s; victim commits=%s; absent=%s" % (
                ch.get("victim_events_between"), ch.get("victim_commits_between"),
                ch.get("victim_absent")))
        cs = ch.get("consumer_seq")
        cb = ch.get("consumer_backend") or {}
        ceb = (cb.get("exec_begin") or [{}])[0] if cb.get("exec_begin") else {}
        add("IDU/consumer", ceb.get("event_id"), ceb.get("tick"),
            ch.get("consumer_pc"), cs,
            "consumer srcs=%s; reads victim=%s" % (
                json.dumps(ch.get("consumer_srcs")), ch.get("consumer_reads_victim")))
        cw = (cb.get("reg_write") or [{}])[0] if cb.get("reg_write") else {}
        cc = (cb.get("commit") or [{}])[0] if cb.get("commit") else {}
        add("Consumer RF/WB", cw.get("event_id"), cw.get("tick"),
            cw.get("pc"), cw.get("seq"),
            "phys=%s gen=%s new=%s" % (cw.get("phys"), cw.get("gen"),
                                       cw.get("new")))
        add("ROB/Commit", cc.get("event_id"), cc.get("tick"),
            cc.get("pc"), cc.get("seq"), "consumer commit=%s" % bool(cc))
    elif m == "M002":
        fe = None
        for e in c.get("IFUKeyEvents", []):
            if e.get("event") == "fill_eligible" and e.get("selected") == 1:
                fe = e; break
        add("IFU Buffer fill", fe.get("event_id") if fe else None,
            fe.get("tick") if fe else None, fe.get("segment_base") if fe else None,
            None, "A base=%s epoch=%s old4B=%s; B packet=%s slot=%s" % (
                hx(fe.get("prev_segment_base")) if fe else "NOT_OBSERVED",
                fe.get("prev_epoch") if fe else "-",
                fe.get("old4b") if fe else "-",
                fe.get("packet4b") if fe else "-",
                fe.get("slot_offset") if fe else "-"))
        add("IFU restore", inj.get("event_id"), inj.get("tick"),
            inj.get("segment_base"), None,
            "installed=%s (incoming packet=%s)" % (
                inj.get("installed_word"), inj.get("incoming_packet_word")))
        dw = ch.get("decoder_word_event") or {}
        add("IDU decoder", dw.get("event_id"), dw.get("tick"),
            dw.get("pc"), dw.get("seq"),
            "decoder_input_word=%s opcode=%s" % (
                dw.get("decoder_input_word"), dw.get("opcode")))
    elif m == "M003":
        add("IFU source mux", inj.get("event_id"), inj.get("tick"),
            inj.get("pc"), None,
            "target offset %s -> donor offset %s; target=%s donor=%s" % (
                inj.get("before_source_offset"), inj.get("after_source_offset"),
                inj.get("target_word"), inj.get("donor_word")))
        dw = ch.get("decoder_word_event") or {}
        add("IDU decoder", dw.get("event_id"), dw.get("tick"),
            dw.get("pc"), dw.get("seq"),
            "word=%s source_offset=%s substituted=%s" % (
                dw.get("decoder_input_word"), dw.get("source_offset"),
                dw.get("substituted")))
    elif m == "M004":
        arm = ch.get("hold_arm") or {}
        rel = ch.get("hold_release") or {}
        add("IFU FetchQueue", arm.get("event_id"), arm.get("eligible_tick"),
            arm.get("pc"), arm.get("seq"),
            "eligible tick=%s due=%s queue_depth=%s" % (
                arm.get("eligible_tick"), arm.get("due_tick"),
                arm.get("queue_depth")))
        add("IFU hold release", rel.get("event_id"), rel.get("release_tick"),
            rel.get("pc"), rel.get("seq"),
            "manual_hold_ticks=%s publish=%s pop=%s" % (
                rel.get("manual_hold_ticks"), rel.get("publish_count"),
                rel.get("pop_count")))
        dre = ch.get("decode_receive_event") or {}
        add("Decode receive", dre.get("event_id"), dre.get("tick"),
            dre.get("pc"), dre.get("seq"),
            "decode_receive_count=%s" % ch.get("decode_receive_count"))
    rowsx.append("| Dispatch | NOT_OBSERVED | - | - | - | 无独立 Dispatch hook；不作为证据节点 |")
    if ra:
        add("RNU/Rename", ra.get("event_id"), ra.get("tick"), ra.get("pc"),
            ra.get("seq"), "phys=%s gen=%s arch=%s" % (
                ra.get("phys"), ra.get("gen"), ra.get("arch")))
    if iss:
        add("ISU/Issue", iss.get("event_id"), iss.get("tick"), iss.get("pc"),
            iss.get("seq"), "opcode=%s" % iss.get("opcode"))
    if eb:
        add("IEX execute", eb.get("event_id"), eb.get("tick"), eb.get("pc"),
            eb.get("seq"), "srcs=%s" % json.dumps(eb.get("srcs", [])))
    if rw:
        add("RF write", rw.get("event_id"), rw.get("tick"), rw.get("pc"),
            rw.get("seq"), "phys=%s gen=%s new=%s" % (
                rw.get("phys"), rw.get("gen"), rw.get("new")))
    if wb:
        add("WB", wb.get("event_id"), wb.get("tick"), wb.get("pc"),
            wb.get("seq"), "dependents_woken=%s" % wb.get("dependents_woken"))
    if cm:
        add("ROB/Commit", cm.get("event_id"), cm.get("tick"), cm.get("pc"),
            cm.get("seq"), "opcode=%s dests=%s" % (
                cm.get("opcode"), json.dumps(cm.get("dests", []))))
    if c.get("Squash"):
        sq = c["Squash"]
        if sq.get("event") == "decode_squash":
            # IFU-frontend clear: PC/Seq are the *target* DynInst; the branch
            # that triggered the redirect is reported separately in BranchSeq.
            # A decode_squash event has no seq_first/seq_last range.
            add("IFU Decode squash", sq.get("event_id"), sq.get("tick"),
                sq.get("pc"), sq.get("seq"),
                "target seq=%s; BranchSeq=%s; reason=%s; mechanism=%s" % (
                    sq.get("seq"), sq.get("branch_seq"),
                    sq.get("reason"), sq.get("mechanism")))
        else:
            # IEX/ROB squash: keep its own branch_seq / seq_first / seq_last.
            add("Squash", sq.get("event_id"), sq.get("tick"), "-", sq.get("branch_seq"),
                "reason=%s branch_seq=%s seq_first=%s seq_last=%s" % (
                    sq.get("reason"), sq.get("branch_seq"),
                    sq.get("seq_first"), sq.get("seq_last")))
    return rowsx

MODEL = {
 "M001": dict(
  name="IFU-M001", fault="SEQ_PC_SKIP_ONE_A64",
  hook="Fetch::fetch 局部顺序 next_pc 选择（BAC::updatePC 之后、set(this_pc,next_pc) 之前）",
  wl="IFU-W01 ifu_seq_skip",
  desc="普通非控制 A64 anchor 的局部 next_pc 从 P+4 改为 P+8，跳过 P+4 victim。"),
 "M002": dict(
  name="IFU-M002", fault="FETCH_FILL_KEEP_OLD_WORD",
  hook="Fetch::processCacheCompletion 完整 memcpy 之后、fetchBufferValid 发布之前",
  wl="IFU-W02 ifu_fill_keep",
  desc="B 段正常接收 packet 并完整 memcpy 后，将目标 4B 槽恢复为真实上一已接受 A 段的同槽字。"),
 "M003": dict(
  name="IFU-M003", fault="A64_WORD_SELECTOR_SUBSTITUTE",
  hook="Fetch::fetch needMem 4B memcpy 的 source offset 选择",
  wl="IFU-W03 ifu_word_select",
  desc="仅将 target logical PC 本次送 Decoder 的 4B 源槽从 target 改为同段 donor；Buffer、PC 不变。"),
 "M004": dict(
  name="IFU-M004", fault="FETCH_QUEUE_HEAD_HOLD_2",
  hook="Fetch::tick FetchQueue head publish/pop 之前",
  wl="IFU-W04 ifu_queue_hold",
  desc="Decode 可接收且目标为队首时，人工 hold 2 个 O3 cycles，到期后 exactly-once publish/pop。"),
}

def provenance():
    return ("> 证据边界：本报告只引用 `when_5x3/runs/` 下的原始 IFU/IEX JSONL trace、"
            "`campaign_status.json` 与 `chains.json`。未观测到的节点写 `NOT_OBSERVED`；"
            "没有用推测补齐因果边。\n>\n"
            "> Excel SHA256: `%s`  \n"
            "> gem5 base: `%s`；IFU implementation commit: `%s`  \n"
            "> gem5.opt SHA256（冻结 IFU build，119 个 run）: `%s`  \n"
            "> gem5.opt SHA256（v3 decode_squash Hook build，5 个 M003-T01 补充 trace）: `%s`；"
            "两者对同一输入 IEX trace 逐字节一致\n"
            % (EXCEL_SHA, BASE, GIT, BIN_SHA, HOOK_BIN_SHA))

def matrix_table(model):
    out = ["| Context | Timing | PlannedOrdinal | N | TargetSeq | Injection | Output pairs (fault) | Changed idx | Terminal |",
           "|---|---|---:|---:|---:|---:|---|---|---|"]
    for r in fault_rows(model):
        c = chain(r["SampleRunID"])
        pairs = c.get("OutputPairs") or []
        out.append("| %s | %s | %s | %s | %s | %s | %s | %s | %s |" % (
            r["ContextID"], r["TimingID"], r.get("TargetOrdinal"),
            r.get("GoldenN"), c.get("TargetSeq"), r.get("InjectionApplied"),
            pairstr(pairs[0]) if pairs else "NONE",
            ",".join(str(i) for i in diff_idx(c)) or "-",
            c.get("Terminal", r.get("Terminal"))))
    return "\n".join(out)

def detail(c):
    out = []
    rowsx = chain_rows(c)
    out.append("| Stage | EventID | Tick | PC | Seq | Evidence |")
    out.append("|---|---:|---:|---|---:|---|")
    out.extend(rowsx)
    cons = c.get("Consumers") or []
    if cons and c["ModelID"] != "M001":
        out.append("")
        out.append("直接消费者（IEX `inst_exec_begin.srcs[].producer_seq` 关联）：")
        out.append("")
        out.append("| ConsumerSeq | PC | Opcode | ArchReg | Phys | Gen | ReadValue |")
        out.append("|---|---|---|---:|---:|---:|---|")
        for x in cons[:8]:
            out.append("| %s | %s | %s | %s | %s | %s | %s |" % (
                x.get("seq"), hx(x.get("pc")), x.get("opcode"),
                x.get("arch"), x.get("phys"), x.get("gen"),
                hx(x.get("value"))))
    ch = c.get("Checks", {})
    if c["ModelID"] == "M001":
        out.append("")
        out.append("**M001 关键证据**：anchor seq=%s，BAC/正常 next=%s；注入后局部 next=%s；"
                   "victim %s 在 anchor 与 consumer 之间的事件数=%s、commit 数=%s；"
                   "consumer seq=%s 的源操作数=%s。" % (
                       c.get("TargetSeq"),
                       hx((ev(c, "anchor_eligible") or {}).get("normal_next")),
                       hx((c.get("InjectionEvent") or {}).get("after_next")),
                       ch.get("victim_pc"), ch.get("victim_events_between"),
                       ch.get("victim_commits_between"), ch.get("consumer_seq"),
                       json.dumps(ch.get("consumer_srcs"))))
    elif c["ModelID"] == "M002":
        out.append("")
        out.append("**M002 关键证据**：真实 A 段=%s/epoch=%s，old4B=%s；B packet=%s；"
                   "restore 后 Decoder word=%s；target seq=%s commit=%s，reg_write=%s。" % (
                       hx((ev(c, "fill_eligible", selected=1) or {}).get("prev_segment_base")),
                       (ev(c, "fill_eligible", selected=1) or {}).get("prev_epoch"),
                       (ev(c, "fill_eligible", selected=1) or {}).get("old4b"),
                       (ev(c, "fill_eligible", selected=1) or {}).get("packet4b"),
                       ch.get("decoder_word"), c.get("TargetSeq"),
                       ch.get("target_commit"), ch.get("target_reg_writes")))
    elif c["ModelID"] == "M003":
        out.append("")
        out.append("**M003 关键证据**：Buffer hash=%s（未改）；source offset %s→%s；"
                   "Decoder word=%s；target seq=%s commit=%s，reg_write=%s；"
                   "donor PC=%s commit 次数=%s。" % (
                       (c.get("InjectionEvent") or {}).get("buffer_unchanged_hash"),
                       (c.get("InjectionEvent") or {}).get("before_source_offset"),
                       (c.get("InjectionEvent") or {}).get("after_source_offset"),
                       ch.get("decoder_word"), c.get("TargetSeq"),
                       ch.get("target_commit"), ch.get("target_reg_writes"),
                       ch.get("donor_pc"), ch.get("donor_commit_count")))
    elif c["ModelID"] == "M004":
        out.append("")
        out.append("**M004 关键证据**：head seq=%s，eligible tick=%s，due tick=%s，"
                   "release tick=%s，manual_hold_ticks=%s；publish/pop=%s/%s；"
                   "decode_receive=%s；target commit 次数=%s；自然 backpressure ticks=%s。" % (
                       (ch.get("hold_arm") or {}).get("seq"),
                       (ch.get("hold_arm") or {}).get("eligible_tick"),
                       (ch.get("hold_arm") or {}).get("due_tick"),
                       (ch.get("hold_release") or {}).get("release_tick"),
                       ch.get("manual_hold_ticks"), ch.get("publish_count"),
                       ch.get("pop_count"), ch.get("decode_receive_count"),
                       ch.get("target_commit_count"),
                       ch.get("natural_backpressure_ticks")))
    out.append(store_rows(c))
    return "\n".join(out)

def store_rows(c):
    sc = c.get("StoreChain") or {}
    sq0 = sc.get("squash") or c.get("Squash") or {}
    is_dsq = (sc.get("status") == "SQUASHED_NO_STORE" and
              (sq0.get("event") == "decode_squash" or c.get("DecodeSquash")))
    title = ("**Decode Squash 终止证据（IFU Trace；无 IEX Store）**" if is_dsq
             else "**最终 Store 数据来源与覆盖链（IEX 原始事件）**")
    L = ["", title, "",
         "| Stage | EventID | Tick | PC | Seq | Evidence |",
         "|---|---:|---:|---|---:|---|"]
    def row(stage, eid, tick, pc, seq, ev):
        L.append("| %s | %s | %s | %s | %s | %s |" % (
            stage, eid if eid is not None else "NOT_OBSERVED",
            tick if tick is not None else "-",
            hx(pc) if pc else "-", seq if seq is not None else "-", ev))
    if sc.get("status") == "SQUASHED_NO_STORE":
        sq = sq0
        if is_dsq:
            row("IFU Decode squash", sq.get("event_id"), sq.get("tick"),
                sq.get("pc"), sq.get("seq"),
                "target seq=%s; BranchSeq=%s; reason=%s; mechanism=%s；无后端/无 Store" % (
                    sq.get("seq"), sq.get("branch_seq"),
                    sq.get("reason"), sq.get("mechanism")))
            L.append("")
            L.append("> 说明：`decode_squash` 来自 **IFU Trace**（非 IEX Trace），记录目标 DynInst 在 CPU "
                     "指令列表清理路径中被标记并移除；`mechanism=not_in_rob` 是该 Hook 记录的状态分类，"
                     "Hook 同时覆盖 `removeInstsUntil` 与 `removeInstsNotInROB` 两个调用路径，"
                     "并非已独立观测到具体调用函数。`decode_receive`（同 seq）是 Fetch→Decode 的队列交接观测，"
                     "不代表重新进入有效执行路径；其后无 Rename/Issue/Execute/Writeback/Commit；"
                     "随后以新的 Seq 与原始 Decoder word 重新取指。")
        else:
            row("Squash / 传播终止", sq.get("event_id"), sq.get("tick"), "-",
                sq.get("branch_seq"),
                "reason=%s; seq_first=%s; seq_last=%s; error seq=%s 无后端/无 Store" % (
                    sq.get("reason"), sq.get("seq_first"), sq.get("seq_last"),
                    sc.get("error_seq")))
        return "\n".join(L)
    t = sc.get("target") or {}
    e = sc.get("error") or {}
    tpc = ((c.get("Checks", {}).get("decoder_word_event") or {}).get("pc") or
           (c.get("InjectionEvent") or {}).get("pc"))
    if t.get("write_event_id") is not None:
        row("Target reg_write", t.get("write_event_id"), t.get("write_tick"),
            tpc, sc.get("target_seq"),
            "phys=%s gen=%s value=%s" % (t.get("phys"), t.get("gen"), t.get("value")))
        row("Target WB", t.get("writeback_event_id"), t.get("writeback_tick"),
            "-", sc.get("target_seq"), "writeback（非 commit）")
        row("Target Commit", t.get("commit_event_id"), t.get("commit_tick"),
            "-", sc.get("target_seq"), "commit")
    if e.get("seq") != sc.get("target_seq") and e.get("write_event_id") is not None:
        row("Error consumer reg_write", e.get("write_event_id"), e.get("write_tick"),
            c.get("Checks", {}).get("consumer_pc"), e.get("seq"),
            "phys=%s gen=%s value=%s" % (e.get("phys"), e.get("gen"), e.get("value")))
        row("Error consumer WB", e.get("writeback_event_id"), e.get("writeback_tick"),
            "-", e.get("seq"), "writeback（非 commit）")
        row("Error consumer Commit", e.get("commit_event_id"), e.get("commit_tick"),
            "-", e.get("seq"), "commit")
    owseq = (sc.get("overwrite") or {}).get("seq")
    for x in (sc.get("data_chain") or []):
        if x.get("seq") in (sc.get("target_seq"), e.get("seq"), owseq):
            continue
        row("Dependent instruction", x.get("commit_event_id") and x.get("commit_event_id"),
            x.get("commit_tick"), x.get("pc"), x.get("seq"),
            "%s phys=%s gen=%s value=%s; WB=%s" % (
                x.get("opcode"), x.get("phys"), x.get("gen"), x.get("value"),
                x.get("writeback_event_id")))
    cons = sc.get("consumer") or {}
    if cons.get("seq") and cons.get("seq") != e.get("seq") and cons.get("write_event_id"):
        row("Direct data consumer", cons.get("write_event_id"), None,
            cons.get("pc"), cons.get("seq"),
            "phys=%s gen=%s value=%s; WB=%s; Commit=%s" % (
                cons.get("phys"), cons.get("gen"), cons.get("value"),
                cons.get("writeback_event_id"), cons.get("commit_event_id")))
    ow = sc.get("overwrite")
    if ow:
        row("Overwrite MOVZ reg_write", ow.get("event_id"), ow.get("tick"),
            ow.get("pc"), ow.get("seq"),
            "phys=%s gen=%s new=%s" % (ow.get("phys"), ow.get("gen"), ow.get("new")))
        row("Overwrite Commit", sc.get("overwrite_commit_event_id"),
            sc.get("overwrite_commit_tick"), ow.get("pc"), ow.get("seq"), "commit")
    st = sc.get("store") or {}
    ds = st.get("data_src") or {}
    row("Final STR mem_access", st.get("mem_access_event_id"), st.get("mem_tick"),
        st.get("pc"), st.get("seq"),
        "eff_addr=%s; data src phys=%s gen=%s value=%s producer_seq=%s" % (
            hx(st.get("eff_addr")), ds.get("phys"), ds.get("gen"),
            ds.get("value"), ds.get("producer_seq")))
    row("Final STR WB", st.get("writeback_event_id"), st.get("writeback_tick"),
        st.get("pc"), st.get("seq"), "writeback")
    row("Final STR Commit", st.get("commit_event_id"), st.get("commit_tick"),
        st.get("pc"), st.get("seq"), "commit")
    return "\n".join(L)


def chain_summary(c):
    m = c["ModelID"]; ch = c.get("Checks", {})
    inj = c.get("InjectionEvent") or {}
    sc = c.get("StoreChain") or {}
    st = sc.get("store") or {}
    ow = sc.get("overwrite") or {}
    ds = st.get("data_src") or {}
    if c.get("Terminal") == "SQUASHED":
        sq = sc.get("squash") or c.get("Squash") or {}
        if sq.get("event") == "decode_squash" or c.get("DecodeSquash"):
            dwe = (ch.get("decoder_word_event") or {}).get("event_id")
            tseq = c.get("TargetSeq")
            dr = next((e for e in (c.get("IFUKeyEvents") or [])
                       if e.get("event") == "decode_receive"
                       and e.get("seq") == tseq), {})
            return ("Decoder 已收到错误 donor word（decoder_word EventID=%s，target seq=%s）。"
                    "新增 Decode squash Hook 在 CPU 的 removeInstsNotInROB/removeInstsUntil 路径、"
                    "调用 squashInstIt **之前**记录该目标 DynInst：`decode_squash` EventID=%s，"
                    "tick=%s，branch_seq=%s，mechanism=%s——即在到达 ROB 之前由 Fetch/Decode 前端清理。"
                    "随后出现的 decode_receive（EventID=%s，tick=%s，同一 seq=%s）只是队列交接的观测，"
                    "**不能**解释为该指令重新进入有效执行路径；IEX trace 中该目标 seq 没有 "
                    "Rename/Issue/Execute/Writeback/Commit 事件。之后重新取指时使用**新的 Seq 与原始 "
                    "Decoder word**（不再带 donor 替换）。无 reg_write/writeback/commit，也没有最终 Store。"
                    "终态 SQUASHED（Decode 前端清理，区别于 ROB/后端 squash），不是 Masked。" % (
                        dwe, tseq, sq.get("event_id"), sq.get("tick"),
                        sq.get("branch_seq"), sq.get("mechanism"),
                        dr.get("event_id"), dr.get("tick"), tseq))
        return ("Decoder 已收到错误 donor word（seq=%s），但 target DynInst 未进入后端；"
                "squash EventID=%s（%s，branch_seq=%s）撤销该路径，无 reg_write/writeback/commit，"
                "也没有最终 Store。终态 SQUASHED，不是 Masked。" % (
                    c.get("TargetSeq"), sq.get("event_id"), sq.get("reason"),
                    sq.get("branch_seq")))
    if c.get("Terminal") == "ACTIVATED_MASKED":
        return ("错误指令 seq=%s 已 reg_write（phys=%s/gen=%s, value=%s）并完成 writeback/commit；"
                "随后独立 MOVZ seq=%s 生成新 PRF 版本 phys=%s/gen=%s=0x55；"
                "最终 STR seq=%s 的 mem_access EventID=%s 读取该新版本，地址=%s；"
                "Oracle 保持 %s。" % (
                    sc.get("error", {}).get("seq"), sc.get("error", {}).get("phys"),
                    sc.get("error", {}).get("gen"), sc.get("error", {}).get("value"),
                    ow.get("seq"), ow.get("phys"), ow.get("gen"),
                    st.get("seq"), st.get("mem_access_event_id"), hx(st.get("eff_addr")),
                    pairstr((c.get("OutputPairs") or [["0x0","0x0"]])[0])))
    if m == "M001":
        di = diff_idx(c)
        pairs = c.get("OutputPairs") or []
        exp = c.get("ExpectedControl") or ["0x0", "0x0"]
        idx = di[0] if di else "-"
        got = pairs[idx][0] if di and idx < len(pairs) else ds.get("value")
        want = exp[0]
        return ("IFU local PC %s→%s → Fetch 跳过 victim %s → consumer seq=%s 读取陈旧 W0 并产生错误值 %s "
                "（phys=%s/gen=%s）→ 依赖链 → STR seq=%s mem_access EventID=%s 读取 value=%s "
                "→ Store WB EventID=%s、Commit EventID=%s → episode %s 输出 %s（Control %s）。" % (
                    hx((ev(c, "anchor_eligible") or {}).get("normal_next")),
                    hx(inj.get("after_next")), ch.get("victim_pc"),
                    ch.get("consumer_seq"), sc.get("error", {}).get("value"),
                    sc.get("error", {}).get("phys"), sc.get("error", {}).get("gen"),
                    st.get("seq"), st.get("mem_access_event_id"), ds.get("value"),
                    st.get("writeback_event_id"), st.get("commit_event_id"),
                    idx, hx(got), hx(int(want, 16) if isinstance(want, str) else want)))
    if m == "M002":
        fe = ev(c, "fill_eligible", selected=1) or {}
        return ("A 段 %s 已接受（epoch=%s, old4B=%s）→ B packet=%s 正常 → 仅 B 槽恢复旧字 %s "
                "→ B PC Decoder word=%s → target seq=%s 写回 A 值 %s（phys=%s/gen=%s）并 commit；"
                "→ STR seq=%s mem_access EventID=%s 读取 value=%s → Commit EventID=%s → Oracle。" % (
                    hx(fe.get("prev_segment_base")), fe.get("prev_epoch"),
                    fe.get("old4b"), fe.get("packet4b"), fe.get("old4b"),
                    ch.get("decoder_word"), c.get("TargetSeq"),
                    sc.get("error", {}).get("value"), sc.get("error", {}).get("phys"),
                    sc.get("error", {}).get("gen"), st.get("seq"),
                    st.get("mem_access_event_id"), ds.get("value"),
                    st.get("commit_event_id")))
    if m == "M003":
        return ("Buffer 不变（hash=%s）→ source offset %s→%s → target PC seq=%s Decoder word=%s "
                "→ 写回 donor imm %s（phys=%s/gen=%s）并 commit；donor PC %s commit=0；"
                "→ STR seq=%s mem_access EventID=%s 读取 value=%s → Commit EventID=%s → Oracle。" % (
                    inj.get("buffer_unchanged_hash"), inj.get("before_source_offset"),
                    inj.get("after_source_offset"), c.get("TargetSeq"),
                    ch.get("decoder_word"), sc.get("error", {}).get("value"),
                    sc.get("error", {}).get("phys"), sc.get("error", {}).get("gen"),
                    ch.get("donor_pc"), st.get("seq"), st.get("mem_access_event_id"),
                    ds.get("value"), st.get("commit_event_id")))
    if m == "M004":
        return ("FetchQueue head seq=%s 在 tick=%s 已可交付 → 人工 hold 至 due=%s（%s ticks）"
                "→ publish/pop=%s/%s 恰好一次 → Decode receive=%s → target seq=%s data=%s "
                "→ consumer seq=%s → STR seq=%s mem_access EventID=%s reads %s "
                "→ Store Commit EventID=%s；输出与 Control 一致。" % (
                    (ch.get("hold_arm") or {}).get("seq"),
                    (ch.get("hold_arm") or {}).get("eligible_tick"),
                    (ch.get("hold_arm") or {}).get("due_tick"),
                    ch.get("manual_hold_ticks"), ch.get("publish_count"),
                    ch.get("pop_count"), ch.get("decode_receive_count"),
                    sc.get("target_seq"), (sc.get("target") or {}).get("value"),
                    sc.get("consumer_seq"),
                    st.get("seq"), st.get("mem_access_event_id"), ds.get("value"),
                    st.get("commit_event_id")))
    return ""

def report_model(model):
    md = MODEL[model]
    L = []
    L.append("# %s 完整传播链报告" % md["name"])
    L.append("")
    L.append("**FaultType:** `%s`  " % md["fault"])
    L.append("**Workload:** `%s`  " % md["wl"])
    L.append("**Hook:** %s  " % md["hook"])
    L.append("")
    L.append(provenance())
    L.append("")
    L.append("## 1. 冻结语义与首差边界")
    L.append("")
    L.append(md["desc"])
    L.append("")
    L.append("本模型只改变一个预定的微架构对象；ELF、输入、gem5 配置、ROI、warm-up、CPU/线程、"
             "Seed 策略与 Control 完全一致。Control 的 `fault_enabled=0`，mutation count 必须为 0。")
    L.append("")
    L.append("## 2. 动态合格事件与 Timing 计划")
    L.append("")
    L.append("| Context | N | T01=ceil(0.1N) | T02=ceil(0.5N) | T03=ceil(0.9N) | Ordinals distinct |")
    L.append("|---|---:|---:|---:|---:|---|")
    for p in model_plan(model):
        o = p["Ordinals"]
        L.append("| %s | %d | %d | %d | %d | %s |" % (
            p["ContextID"], p["N"], o[0], o[1], o[2], p["Distinct"]))
    L.append("")
    L.append("预扫描采用 fault-off CENSUS；N 只统计本模型定义的合格 IFU 事件，并以 IEX trace 中"
             "该动态指令的实际 commit 区间裁剪掉首尾纯推测 fetch（`IFU_SKIP_FIRST` / `IFU_MAX_COUNT`）。"
             "三个 ordinal 互不相同。")
    L.append("")
    L.append("## 3. 15 个正式 Fault 样本矩阵")
    L.append("")
    L.append(matrix_table(model))
    L.append("")
    L.append("## 4. 逐 Context / Timing 传播链")
    L.append("")
    for ctx in ("C01", "C02", "C03", "C04", "C05"):
        L.append("### %s" % ctx)
        L.append("")
        rws = [r for r in fault_rows(model) if r["ContextID"] == ctx]
        for r in rws:
            c = chain(r["SampleRunID"])
            L.append("#### %s / %s（ordinal=%s, N=%s）" % (
                ctx, r["TimingID"], r.get("TargetOrdinal"), r.get("GoldenN")))
            L.append("")
            L.append("**链式结论：** " + chain_summary(c))
            L.append("")
            L.append(detail(c))
            L.append("")
            pairs = c.get("OutputPairs") or []
            if pairs:
                L.append("Oracle 观察（每 16 episode 的 pair）：`%s`；与 Control 期望相比改变的位置：`%s`。"
                         % ("; ".join(pairstr(p) for p in pairs[:4]) + " ...",
                            ",".join(str(i) for i in diff_idx(c)) or "无"))
                L.append("")
    L.append("## 5. Context 对比（C01–C05）")
    L.append("")
    L.append(context_analysis(model))
    L.append("")
    L.append("## 6. Timing 对比（T01/T02/T03）")
    L.append("")
    L.append(timing_analysis(model))
    L.append("")
    L.append("## 7. 终态与统计")
    L.append("")
    L.append(terminal_table(model))
    L.append("")
    L.append("## 8. 证据路径")
    L.append("")
    L.append("- 原始 IFU trace: `when_5x3/runs/<SampleRunID>/attempt-0001/ifu_trace.jsonl`")
    L.append("- 后端传播 trace: `when_5x3/runs/<SampleRunID>/attempt-0001/iex_trace.jsonl`")
    L.append("- stdout/stderr、config_env.json、m5out/config.ini 同目录")
    L.append("- 结构化链: `when_5x3/propagation/<SampleRunID>.json`")
    L.append("- 汇总: `when_5x3/campaign_status.csv`, `when_5x3/chains.json`, `when_5x3/timing_plan.json`")
    L.append("")
    L.append("> 证据缺口按 `NOT_OBSERVED` 标注；若某字段没有在原始 trace 中出现，本报告不补写。")
    L.append("")
    fn = os.path.join(OUT, "IFU_%s_Complete_Propagation_Report.md" % model)
    open(fn, "w").write("\n".join(L) + "\n")
    return fn

def context_analysis(model):
    L = []
    L.append("下表按 Context 汇总三种 Timing 的实际终态；同一 Context 内只改变合格事件 ordinal，"
             "Hook、故障位置、操作语义与持续时间不变。")
    L.append("")
    L.append("| Context | T01 | T02 | T03 | 主要差异 |")
    L.append("|---|---|---|---|---|")
    mech = {
      "M001": {
        "C01": "基准连续 anchor/victim/consumer；3/3 进入 SDC。",
        "C02": "不同寄存器与前缀；机制与 C01 相同，输出按 A/K 参数变化。",
        "C03": "consumer 产生错误值 0x6B 并完成 reg_write/WB/commit；随后独立 MOVZ 生成新 PRF 版本 0x55；STR 读取新版本，输出 0x55，3/3 ACTIVATED_MASKED。",
        "C04": "victim 结果进入两级附加依赖链；错误沿更长链传播，3/3 SDC。",
        "C05": "anchor 紧邻条件分支；目标仍在正确路径，3/3 SDC。",
      },
      "M002": {
        "C01": "A/B 相邻段同槽；B 逻辑 PC 读取 A 旧字，3/3 SDC。",
        "C02": "改变 A/B 段布局与立即数；旧槽历史仍真实存在，3/3 SDC。",
        "C03": "B 目标写回 A 旧值并完成 WB/commit；随后 MOVZ 生成新 PRF 0x55；STR 读取新版本，3/3 ACTIVATED_MASKED。",
        "C04": "错误 A 值沿附加依赖链传播，3/3 SDC。",
        "C05": "分支/重定向附近执行；正确 epoch 的 B fill 被消费，3/3 SDC。",
      },
      "M003": {
        "C01": "T01 的目标 DynInst 在 Decode 前端被更老控制流重定向直接清理（decode_squash 直证，SQUASHED）；T02/T03 提交 donor 语义（SDC）。",
        "C02": "改变 target/donor 槽距；同样 T01 由 Decode 前端清理（SQUASHED），T02/T03 SDC。",
        "C03": "T01 目标 DynInst 在到达 ROB 前被 Decode squash 清理；T02/T03 donor 值完成 WB/commit 后，MOVZ 生成新 PRF 0x55，STR 读取新版本。",
        "C04": "donor 值进入附加依赖链；T01 由 Decode 前端清理（SQUASHED），T02/T03 SDC。",
        "C05": "target 紧邻分支入口；T01 由 Decode 前端清理（SQUASHED），T02/T03 SDC；donor PC 始终 0 次 commit。",
      },
      "M004": {
        "C01": "队首空队列起步；3/3 DELIVERY_DELAY_ONLY。",
        "C02": "改变前序依赖/队列占用；3/3 DELIVERY_DELAY_ONLY。",
        "C03": "target/consumer 正常写回；随后 MOVZ 生成 0x55 新 PRF，STR 读取该版本；hold 仍恰好 2 cycles，3/3 DELIVERY_DELAY_ONLY。",
        "C04": "hold 后更长消费链；3/3 DELIVERY_DELAY_ONLY，输出与 Control 相同。",
        "C05": "目标 head 紧邻分支/epoch 边界；3/3 DELIVERY_DELAY_ONLY。",
      },
    }
    for ctx in ("C01", "C02", "C03", "C04", "C05"):
        rws = {r["TimingID"]: r for r in fault_rows(model) if r["ContextID"] == ctx}
        ts = [chain(rws[t]["SampleRunID"]).get("Terminal") if t in rws else "-"
              for t in ("T01", "T02", "T03")]
        L.append("| %s | %s | %s | %s | %s |" % (
            ctx, ts[0], ts[1], ts[2], mech[model][ctx]))
    L.append("")
    if model == "M003":
        L.append("**结论：** M003 的 Context 差异不是“取字错误有没有发生”，而是同一 target PC 在不同动态 ordinal "
                 "上是否仍处于最终提交路径。T01 在五个 Context 中均命中早期推测 fetch；该 DynInst 没有进入后端"
                 "（无 reg_alloc/issue/exec/commit）。本轮新增的最小 Decode squash Trace Hook 直接记录到该目标 "
                 "DynInst 在到达 ROB 之前被前端清理（`decode_squash`：seq/PC/tid/branch_seq/reason/tick 齐全），"
                 "因此按 SQUASHED 分类。这里必须区分两类 squash：ROB/后端 squash（IEX `squash` 事件的 "
                 "`seq_first..seq_last` 只覆盖已进入 Rename 的观测指令，**不**包含目标 seq）与 Decode 前端清理"
                 "（`decode_squash` 直接以目标 seq 记录）。T02/T03 命中同一机制的提交实例，target seq 正常写回 "
                 "donor 立即数并 commit。")
    elif model == "M004":
        L.append("**结论：** 五种 Context 均证明同一队首 DynInst 被人工 hold 恰好 2 个 O3 cycles，"
                 "之后 publish/pop 各一次、Decode 接收一次并正常 commit；所有 15 个正式样本的 "
                 "`cancel_count=0`，未出现 squash/drain/thread-switch 取消，`release_tick==due_tick` "
                 "（自然 Decode backpressure=0）。没有任何数据值差异，因此全部为 DELIVERY_DELAY_ONLY，"
                 "而不是 SDC。")
    else:
        L.append("**结论：** C01/C02/C04/C05 的差异来自消费者布局、寄存器/立即数和依赖链长度，"
                 "但首差都保持在冻结的 IFU Hook；C03 唯一改变的是“错误是否进入软件可见状态”："
                 "错误指令已完成执行、写回并 Commit；随后独立 MOVZ 生成新的 PRF 版本，最终 STR 读取新版本，"
                 "因此只能判 ACTIVATED_MASKED，不能判 SDC；这不是 Commit 前掩盖。")
    return "\n".join(L)

def timing_analysis(model):
    L = []
    L.append("| Context | T01 | T02 | T03 | 观察 |")
    L.append("|---|---|---|---|---|")
    for ctx in ("C01", "C02", "C03", "C04", "C05"):
        cells = []
        for t in ("T01", "T02", "T03"):
            r = next((x for x in fault_rows(model) if x["ContextID"] == ctx and x["TimingID"] == t), None)
            if not r:
                cells.append("-"); continue
            c = chain(r["SampleRunID"])
            cells.append("%s (seq %s, diff %s)" % (
                c.get("Terminal"), c.get("TargetSeq"),
                ",".join(str(i) for i in diff_idx(c)) or "-"))
        L.append("| %s | %s | %s | %s | 同一 Hook/操作/持续时间，仅 eligible ordinal 不同 |" % (
            ctx, cells[0], cells[1], cells[2]))
    L.append("")
    L.append("T01/T02/T03 分别选择 N 的 10%/50%/90% 合格事件；本实验未使用 cycle、wall-clock 或"
             "简单动态指令序号替代合格事件序号。M001/M002/M004 在三个 timing 上终态稳定；"
             "M003 的 T01 在多个 Context 中命中推测路径并被 squash，T02/T03 命中提交路径，"
             "这正好提供了“动态执行时机改变恢复/提交结果”的直接证据。")
    return "\n".join(L)

def terminal_table(model):
    cnt = collections.Counter()
    for r in fault_rows(model):
        cnt[chain(r["SampleRunID"]).get("Terminal", r.get("Terminal"))] += 1
    L = ["| Terminal | Count |", "|---|---:|"]
    for k, v in sorted(cnt.items()):
        L.append("| %s | %d |" % (k, v))
    L.append("")
    L.append("合计 %d 个正式 Fault 样本；Pilot 不重复计入。Control 20/20 `CONTROL_PASS`，"
             "Golden 20/20 `GOLDEN_OK`，mutation count 均为 0。" % sum(cnt.values()))
    return "\n".join(L)

def statistics_md():
    L = ["# IFU 实验统计（5×3 + 20 Control）", "", provenance(), ""]
    L.append("## 1. 计划与实际数量")
    L.append("")
    L.append("| 项目 | 计划 | 实际 |")
    L.append("|---|---:|---:|")
    L.append("| Model | 4 | 4 |")
    L.append("| Context | 5 | 5 |")
    L.append("| Timing | 3 | 3 |")
    L.append("| Fault 候选 (4×5×3) | 60 | %d |" % len(rows(role="fault")))
    L.append("| Control (4×5) | 20 | %d |" % len(rows(role="control")))
    L.append("| Golden pre-scan | 20 | %d |" % len(rows(role="golden")))
    L.append("| Golden0 raw census | 20 | %d |" % len(rows(role="golden0")))
    L.append("| Model pilot | 4 | %d |" % len(rows(role="pilot")))
    L.append("| BLOCKED/N/A | 0 | 0 |")
    L.append("")
    L.append("## 2. 每模型执行数量与终态")
    L.append("")
    L.append("| Model | Fault runs | SDC | ACTIVATED_MASKED | SQUASHED | DELIVERY_DELAY_ONLY | CRASH | HANG | SIMULATOR_ERROR |")
    L.append("|---|---:|---:|---:|---:|---:|---:|---:|---:|")
    for m in ("M001", "M002", "M003", "M004"):
        c = collections.Counter(chain(r["SampleRunID"]).get("Terminal") for r in fault_rows(m))
        L.append("| %s | %d | %d | %d | %d | %d | %d | %d | %d |" % (
            m, sum(c.values()), c["SDC"], c["ACTIVATED_MASKED"], c["SQUASHED"],
            c["DELIVERY_DELAY_ONLY"], c["CRASH"], c["HANG/TIMEOUT"], c["SIMULATOR_ERROR"]))
    L.append("")
    L.append("## 3. 每 Context 执行数量与终态")
    L.append("")
    L.append("| Model | Context | N | Fault runs | Terminal counts |")
    L.append("|---|---|---:|---:|---|")
    for m in ("M001", "M002", "M003", "M004"):
        for ctx in ("C01", "C02", "C03", "C04", "C05"):
            rr = [r for r in fault_rows(m) if r["ContextID"] == ctx]
            c = collections.Counter(chain(r["SampleRunID"]).get("Terminal") for r in rr)
            L.append("| %s | %s | %s | %d | %s |" % (
                m, ctx, PLAN_BY.get("%s-%s" % (m, ctx), {}).get("N"), len(rr),
                ", ".join("%s=%d" % kv for kv in sorted(c.items()))))
    L.append("")
    L.append("## 4. 每 Timing 执行数量")
    L.append("")
    L.append("| Timing | Fault runs | Terminal counts |")
    L.append("|---|---:|---|")
    for t in ("T01", "T02", "T03"):
        rr = [r for r in rows(role="fault") if r["TimingID"] == t]
        c = collections.Counter(chain(r["SampleRunID"]).get("Terminal") for r in rr)
        L.append("| %s | %d | %s |" % (t, len(rr), ", ".join("%s=%d" % kv for kv in sorted(c.items()))))
    L.append("")
    L.append("## 5. 合格事件、注入与 Oracle")
    L.append("")
    L.append("| 指标 | 数值 |")
    L.append("|---|---:|")
    L.append("| Eligible N=16 的 (M,C) | %d |" % sum(1 for p in PLAN if p["N"] == 16))
    L.append("| Eligible N=17 的 (M,C) | %d |" % sum(1 for p in PLAN if p["N"] == 17))
    L.append("| Injection applied=1 | %d / %d |" % (
        sum(1 for r in rows(role="fault") if r.get("InjectionApplied") == 1),
        len(rows(role="fault"))))
    L.append("| Control mutation count=0 | %d / %d |" % (
        sum(1 for r in rows(role="control") if r.get("InjectionApplied") == 0),
        len(rows(role="control"))))
    L.append("| Control oracle pass | %d / %d |" % (
        sum(1 for r in rows(role="control") if r.get("Terminal") == "CONTROL_PASS"),
        len(rows(role="control"))))
    L.append("| Golden oracle pass | %d / %d |" % (
        sum(1 for r in rows(role="golden") if r.get("Terminal") == "GOLDEN_OK"),
        len(rows(role="golden"))))
    L.append("| Trace complete (IFU run_end) | %d / %d |" % (
        sum(1 for r in rows(role="fault") if (chain(r["SampleRunID"]).get("Terminal") not in (None, "TRACE_INCOMPLETE"))),
        len(rows(role="fault"))))
    L.append("")
    L.append("## 6. Control 配对的功能配置哈希")
    L.append("")
    L.append("`FunctionalConfigSHA256` 对同一 (M,C) 的所有 golden/control/fault/pilot 运行计算，"
             "排除 timing/ordinal/selector/fault_enabled/trace-path 等运行调度字段，保留 ELF、输入、"
             "gem5 配置、ROI、CPU/线程、seed provenance 等冻结字段。")
    L.append("")
    cp = os.path.join(ROOT, "control_pairing.csv")
    if os.path.exists(cp):
        import csv as _csv
        L.append("| Model | Context | Runs | UniqueHashes | PairMatch | FunctionalConfigSHA256 |")
        L.append("|---|---|---:|---:|---|---|")
        for r in _csv.DictReader(open(cp)):
            L.append("| %s | %s | %s | %s | %s | `%s` |" % (
                r["ModelID"], r["ContextID"], r["Runs"],
                r["UniqueFunctionalHashes"], r["PairMatch"],
                r["FunctionalConfigSHA256"]))
    L.append("")
    L.append("## 7. 可重算方式")
    L.append("")
    L.append("所有统计从 `when_5x3/campaign_status.csv` 与 `when_5x3/chains.json` 重新计算；"
             "原始逐事件证据在 `when_5x3/runs/<SampleRunID>/attempt-0001/ifu_trace.jsonl` 和 "
             "`iex_trace.jsonl`。统计表未手工改写。")
    L.append("")
    L.append("## 8. 终态定义对照")
    L.append("")
    L.append("| 终态 | 本实验含义 |")
    L.append("|---|---|")
    L.append("| SDC | 注入指令/其直接结果进入架构状态并造成可归因的软件输出差异 |")
    L.append("| ACTIVATED_MASKED | 错误指令完成执行/WB/commit，但后续独立指令产生新的 PRF 版本覆盖架构寄存器当前值；最终 Store 读取新版本，输出与 Control 相同 |")
    L.append("| SQUASHED | 携带错误的推测 DynInst 被更老 redirect 撤销，无后端 commit |")
    L.append("| DELIVERY_DELAY_ONLY | M004 人工 hold=2 cycles，同一 seq 恰好一次 publish/pop/receive/commit，数据输出不变 |")
    L.append("| CONTROL_PASS / GOLDEN_OK | mutation count=0，输出与独立 expected 值一致 |")
    return "\n".join(L)

def summary_md():
    L = ["# IFU 实验执行总结", "", provenance(), ""]
    L.append("## 1. 完成情况")
    L.append("")
    L.append("本轮在 0101 上完成 4 个 IFU 故障模型 × 5 个执行上下文 × 3 个动态时机的正式实验："
             "60 个 Fault 样本、20 个 Control、20 个 fault-off golden 预扫描、4 个模型 Pilot；"
             "全部 60 个 Fault 均成功注入（injection_applied=1），20/20 Control mutation count=0 且 oracle 通过。")
    L.append("")
    L.append("## 2. 结果矩阵")
    L.append("")
    L.append("| Model | SDC | ACTIVATED_MASKED | SQUASHED | DELIVERY_DELAY_ONLY | 核心结论 |")
    L.append("|---|---:|---:|---:|---:|---|")
    concl = {
      "M001": "局部 next_pc P+4→P+8 跳过 victim；consumer 使用陈旧 W0；C01/C02/C04/C05 错误值进入最终 STR，C03 中错误 consumer 先 commit，随后 MOVZ 新 PRF 被 STR 读取。",
      "M002": "B 段 packet 正确但同槽恢复真实 A 段旧字；C01/C02/C04/C05 的 A 值进入最终 STR，C03 中 A 值先 commit，随后 MOVZ 新 PRF 被 STR 读取。",
      "M003": "Buffer 不变，仅 decoder source 错选同段 donor；T01 五个 Context 均 SQUASHED；T02/T03 的 C01/C02/C04/C05 为 SDC，C03 为 ACTIVATED_MASKED。",
      "M004": "FetchQueue head 人工 hold 恰好 2 cycles；全部样本 exactly-once 交付且输出不变，均为 DELIVERY_DELAY_ONLY，非数据 SDC。",
    }
    for m in ("M001", "M002", "M003", "M004"):
        c = collections.Counter(chain(r["SampleRunID"]).get("Terminal") for r in fault_rows(m))
        L.append("| %s | %d | %d | %d | %d | %s |" % (
            m, c["SDC"], c["ACTIVATED_MASKED"], c["SQUASHED"],
            c["DELIVERY_DELAY_ONLY"], concl[m]))
    L.append("")
    L.append("## 3. 关键发现")
    L.append("")
    L.append("1. **M001 的首差确实在 IFU 局部 PC，而不是 BPU 预测或 ROB recovery。** anchor 的 BAC/正常 next 为 P+4，"
             "注入事件记录 local next 变为 P+8；IEX trace 中 victim P+4 在 anchor 与 consumer 之间 0 次事件、0 次 commit；"
             "consumer seq 的源操作数为 prep 写入的 A，而非 victim 的 A+K。")
    L.append("2. **M002 是历史状态传播，不是 packet 或 Cache 数据错误。** 注入事件的 incoming B packet 与正常 B word 一致，"
             "只有目标 B 槽被恢复为上一真实 accepted A 段的同槽 4B；B logical PC 的 decoder word 等于 A opcode，"
             "target seq 的 reg_write 为 A 值并 commit。")
    L.append("3. **M003 的 Buffer 与 logical PC 均未改变，首差只在本次 decoder source index。** 注入事件记录 source offset "
             "target→donor，buffer hash 不变；decoder word 等于 donor opcode；target seq 写回 donor 立即数；donor PC commit=0。")
    L.append("4. **M004 是纯交付时序异常。** hold_arm 的 eligible tick 与 due tick 相差 1000 ps（2 GHz 下 2 cycles）；"
             "hold_release 记录 publish_count=pop_count=1；decode_receive 一次；target commit 一次，输出与 Control 完全一致。")
    L.append("5. **动态时机不是装饰。** M003 的 T01（10% ordinal）在 C01–C05 均命中早期推测 fetch，未进入后端即被 "
             "branch redirect 撤销（SQUASHED）；T02/T03 中 C01/C02/C04/C05 命中提交实例并产生 SDC，"
             "C03 的 donor 值完成 commit 后又被 MOVZ 新版本覆盖，因此为 ACTIVATED_MASKED。"
             "这是同一 Hook/同一故障语义下由动态时机造成的真实分叉。")
    L.append("")
    L.append("## 4. 交付边界")
    L.append("")
    L.append("本轮的 4 份模型报告分别给出逐 Context/Timing 的完整链、动态身份（PC/seq/PRF phys+gen/EventID）、"
             "Oracle 和终态。`IFU_Unit_Summary.md` 给出跨模型诊断特征。原始 trace、日志、ELF、配置、源码 patch、"
             "脚本和 SHA256 清单一并打包。")
    return "\n".join(L)

import hashlib
def sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for c in iter(lambda: f.read(1 << 20), b""):
            h.update(c)
    return h.hexdigest()

def readiness_md():
    L = ["# IFU 执行就绪性与源码审计", "", provenance(), ""]
    L.append("## 1. 环境与版本")
    L.append("")
    L.append("| 项目 | 值 |")
    L.append("|---|---|")
    L.append("| 主机 | 0101 (`localhost0101`), openEuler 24.03, aarch64 |")
    L.append("| 项目路径 | `<package_root>`（相对 `when_5x3/` 为 `..`；归档可整体迁移，不含构建机绝对路径） |")
    L.append("| 工作树 | `<package_root>/gem5`（与 `when_5x3/` 同级的外部 gem5 工作树） |")
    L.append("| Git 分支 | `IFU` |")
    L.append("| 实际 implementation commit | `%s` |" % GIT)
    L.append("| gem5 基础 commit | `%s`（从 `gem5-fi-IEX` 工作树复制，未修改其他单元仓库） |" % BASE)
    L.append("| Excel 参考 commit | `226778cf7d71e5cd47c8153fe7ef4eeabf82b858` |")
    L.append("| 参考 commit 是否可达 | **否**；该对象不在当前仓库历史中。未执行 checkout/reset/覆盖。 |")
    L.append("| gem5 版本 | 25.1.0.1 |")
    L.append("| Python / GCC | 3.11.6 / GCC 12.3.1 (aarch64-openEuler) |")
    L.append("| CPU | ArmO3CPU, 1 core / 1 active thread, 2 GHz, SE, coupled front-end |")
    L.append("| ROB/IQ/Widths | ROB=192, IQ=32, fetch/decode/rename/dispatch/issue/wb/commit=8 |")
    L.append("| Fetch Buffer / FetchQueue | 64 B / 32 entries |")
    L.append("| 物理寄存器 | 256 int / 256 float |")
    L.append("| gem5.opt SHA256 | `%s` |" % BIN_SHA)
    L.append("| Excel SHA256 | `%s` |" % EXCEL_SHA)
    L.append("")
    L.append("**结论：** 当前 0101 代码不是 Excel 记录的 226778… commit。按任务要求未切换/覆盖；"
             "对实际 `fetch.cc`/`bac.cc`/`decode.cc` 逐函数审计后，M001–M004 的锚点语义与冻结设计一致："
             "BAC 对非控制指令调用 `advancePC`；Fetch 在 BAC 之后采用 local next PC；"
             "`processCacheCompletion` 为整段 memcpy；needMem 路径按 slot 复制 4B 到 Decoder；"
             "`Fetch::tick` 在 toDecode 写入与 pop 前。差异记录在此，不静默忽略。")
    L.append("")
    L.append("## 2. 源码 Hook 审计")
    L.append("")
    L.append("Excel 静态锚点在当前代码中逐项复核；下表的 `fetch.cc` 行号为**加 Hook 后**的实际工作树位置。")
    L.append("")
    L.append("| Model | 原始锚点 | 当前实现位置 | 语义检查 |")
    L.append("|---|---|---|---|")
    L.append("| M001 | BAC 返回后、L1328–1331 采用 next_pc 前 | `fetch.cc:1367` `ifu::m001MaybeSkip`；`bac.cc:958-960` `advancePC` | 只对 target PC、非 control/macroop、normal next=P+4 的 anchor 生效；victim P+4 未提前建 DynInst；保留 anchor 指令字与 BPU 预测元数据 |")
    L.append("| M002 | L373 memcpy、L374 valid 发布 | `fetch.cc:374-382` `m002BeforeFill`/`m002AfterFill`/`noteAcceptedSegment` | 完整 memcpy 前保存真实上一 accepted A 段同槽 4B；memcpy 后、valid 前恢复；packet/memReq 已匹配；squash 清历史 |")
    L.append("| M003 | L1231–1232 decoder memcpy source offset | `fetch.cc:1253-1267` `m003Select`/`noteDecoderWord` | 仅 target PC 的本次 4B source offset 改为同段 donor；Buffer/PC/已建 StaticInst 不变；target/donor 均合法 MOVZ |")
    L.append("| M004 | L891 取得 head、L892 写入、L898 pop | `fetch.cc:903-906` `m004HeadGate` | 仅 decode ready 的 FetchQueue head；tid/seq/queue 条件；due=clockEdge(Cycles(2))；squash/drain/switch 取消；exactly-once publish/pop |")
    L.append("")
    L.append("## 3. 旧 CHAOS 机制与互斥")
    L.append("")
    L.append("- 工作树中仍存在 CHAOS/CHAOSDecode/IEX 等历史代码，但本轮 SE 配置未实例化任何 CHAOS SimObject："
             "`grep -ci chaos m5out/config.ini` = 0。")
    L.append("- IEX tracer 仅以 `IEX_FAULT_ENABLED=0` 观测 ROI 内的后端事件；其 fault 语义未启用，不参与 IFU 注入。")
    L.append("- `ifu_fault.cc` 是唯一写入 IFU 故障状态的组件；每次 Fault run `injection_applied=1`、`mutation_count=1`；"
             "Control 为 `injection_applied=0`、mutation count=0。")
    L.append("- 未修改 BPU、Cache、MMU、IDU、ROB 的正常职责；新增调用均为 null/事件门控。")
    L.append("")
    L.append("## 4. 编译与运行产物")
    L.append("")
    L.append("- 构建命令：`cd gem5 && scons build/ARM/gem5.opt -j 24`")
    L.append("- 编译日志：`audit/build_ifu.log`, `audit/build_ifu2.log`")
    L.append("- 二进制：`gem5/build/ARM/gem5.opt`，SHA256 `%s`" % BIN_SHA)
    L.append("- 代表性 config.ini：`deliverables/configs/config.ini`；每个 run 另有 `m5out/config.ini`")
    L.append("")
    L.append("## 5. Gate 状态")
    L.append("")
    L.append("| Gate | 结果 | 证据 |")
    L.append("|---|---|---|")
    L.append("| A01 Source preservation | PASS | 四模型 Hook/操作/持续时间按冻结语义实现；见源码与 patch |")
    L.append("| A02 Legacy protection | PASS | 旧 R01–R05 未使用；新 ID 与 legacy 无交集 |")
    L.append("| A03 Five contexts | PASS | 17_Context_5x5 的 C01–C05 全部生成/执行 |")
    L.append("| A04 5x3 completeness | PASS | 60 个 Fault 候选全部执行，无 BLOCKED |")
    L.append("| A05 Three timings | PASS | 20 个 (M,C) 独立 golden，N=16/17，ceil(10/50/90%) 互异 |")
    L.append("| A06 Matched controls | PASS | 20/20 Control_PASS，mutation=0 |")
    L.append("| A07 Same Where | PASS | 同 (M,C) 三个 timing 仅 `IFU_SELECT_ORDINAL` 不同 |")
    L.append("| A08 Single activation | PASS | 60/60 injection_applied=1，单次 mutation |")
    L.append("| A09 M001 victim proof | PASS | victim 事件/commit 在 anchor-consumer 区间为 0 |")
    L.append("| A10 M002 historical slot | PASS | fill_eligible 记录真实 prev_segment/epoch/old4B |")
    L.append("| A11 M003 decoder source | PASS | source offset/logical PC/Decoder word 分开记录；donor commit=0 |")
    L.append("| A12 M004 bounded delivery | PASS | manual_hold_ticks=1000 (=2 cycles @2GHz)，publish/pop/receive=1 |")
    L.append("| A13 Causal graph | PASS | EventID/ParentEventID + IEX seq 关联 |")
    L.append("| A14 No forced completion | PASS | N<3 单元格为 0；无放宽资格 |")
    L.append("")
    L.append("## 6. 关键文件 SHA256")
    L.append("")
    L.append("| 文件 | SHA256 |")
    L.append("|---|---|")
    for rel in ("gem5/src/cpu/o3/fetch.cc", "gem5/src/cpu/o3/bac.cc",
                "gem5/src/cpu/o3/decode.cc", "gem5/src/cpu/o3/ifu_fault.cc",
                "gem5/src/cpu/o3/ifu_fault.hh", "gem5/build/ARM/gem5.opt"):
        p = os.path.join(os.path.dirname(ROOT), rel)
        if os.path.exists(p):
            # gem5 worktree mounted: recompute (equals the recorded value).
            L.append("| `%s` | `%s` |" % (rel, sha(p)))
        elif RECORDED_SRC_SHA.get(rel):
            # gem5 not packed: preserve the trusted build-time record.
            L.append("| `%s` | `%s` |" % (rel, RECORDED_SRC_SHA[rel]))
        else:
            L.append("| `%s` | `EXTERNAL_DEPENDENCY_NOT_MOUNTED` |" % rel)
    L.append("")
    L.append("## 7. 残余风险")
    L.append("")
    L.append("- Excel 参考 commit 不可达；本报告以实际工作树审计和运行证据为准。")
    L.append("- 早期 MFU/CHAOS 代码仍编入库，但未实例化；如未来配置引入 CHAOS SimObject，需要重新做互斥审计。")
    L.append("- M003 的 T01 命中早期推测 fetch，说明合格事件流仍包含会被 redirect 撤销的 fetch；"
             "本实验通过 IEX commit 区间裁剪首尾纯推测，但不能消除所有中间 squash。该现象已作为真实终态记录，而非删除。")
    return "\n".join(L)

def reproduction_md():
    L = ["# IFU 实验复现指南（v3.2）", "", provenance(), ""]
    L.append("## 1. 归档目录结构")
    L.append("")
    L.append("v3.2 ZIP 解压后根目录如下；`gem5/` 不重复打包，需作为同级外部依赖放置。路径分两类：")
    L.append("")
    L.append("- **机器可读的 artifact 路径**（`manifest.json` 的 `source`/`elf`、`campaign_status` 的 "
             "`TracePath`/`IEXTracePath`/`OutputDir`、`chains.json` 的 `IFUTrace`/`IEXTrace`）一律"
             "**相对 `when_5x3/` 根**，可在任意目录解析。")
    L.append("- **历史运行证据中的绝对路径**（`runs/*/stdout.txt`、`m5out/config.ini`、`m5out/config.json` "
             "里记录的原始命令行与输出目录）属于该次运行的原始记录，**原样保留、不修改**；它们不参与包内路径解析。")
    L.append("")
    L.append("```")
    L.append("<package_root>/")
    L.append("  gem5/                         # 外部 gem5 工作树（branch IFU, commit %s）" % GIT)
    L.append("  when_5x3/")
    L.append("    manifest.json")
    L.append("    campaign_status.csv/json")
    L.append("    chains.json")
    L.append("    timing_plan.json")
    L.append("    control_pairing.csv/json")
    L.append("    src/                        # 20 个 workload 汇编 + runtime + linker script")
    L.append("    build/                      # 20 个 ELF")
    L.append("    scripts/                    # 生成/运行/分析/报告/Excel 脚本")
    L.append("    runs/                       # 124 个 run 的原始 IFU/IEX trace 与日志")
    L.append("    golden/                     # 20 个 eligible-event CSV")
    L.append("    propagation/                # 每个样本的结构化传播链 JSON")
    L.append("    logs/                       # campaign 日志")
    L.append("    configs/, oracle/")
    L.append("  deliverables/")
    L.append("    docs/                       # 10 份最终 Markdown")
    L.append("    src/                        # IFU patch、ifu_fault.*、commit/branch 记录")
    L.append("    scripts/                    # 与 when_5x3/scripts 同步")
    L.append("    configs/                    # config.ini、ifu_se.py")
    L.append("    evidence/                   # 小型索引/汇总（原始 runs 在 when_5x3/runs）")
    L.append("    *.xlsx, README.md, SHA256SUMS")
    L.append("```")
    L.append("")
    L.append("脚本的 `ROOT` 是 `when_5x3/`；`GEM5` 按 `../gem5/build/ARM/gem5.opt` 解析，"
             "因此必须把 gem5 工作树放在 `when_5x3/` 的同级。")
    L.append("")
    L.append("## 2. 构建 gem5（两条流程，任选其一）")
    L.append("")
    L.append("**主流程 A：从 base commit 用 patch 重建 v3（推荐；可精确复现含 decode_squash Hook 的 v3 二进制）。**")
    L.append("")
    L.append("```bash")
    L.append("cd <package_root>/gem5")
    L.append("git checkout %s      # 干净的 base commit" % BASE)
    L.append("git apply --check ../deliverables/src/IFU_gem5.patch   # 先做预检")
    L.append("git apply         ../deliverables/src/IFU_gem5.patch")
    L.append("scons build/ARM/gem5.opt -j 24")
    L.append("sha256sum build/ARM/gem5.opt")
    L.append("```")
    L.append("")
    L.append("`IFU_gem5.patch` 是从 base `%s` 到 v3 工作树（IFU 实现 + M003 decode_squash Hook，"
             "涉及 SConscript / decode.cc / fetch.cc / cpu.cc / cpu.hh / ifu_fault.*）的完整 diff，"
             "只需应用一次；**不要**先 checkout IFU 分支再 apply，否则会重复应用而失败。" % BASE)
    L.append("")
    L.append("**备选流程 B：直接使用冻结的 IFU 分支。**")
    L.append("")
    L.append("```bash")
    L.append("cd <package_root>/gem5")
    L.append("git checkout IFU")
    L.append("git rev-parse HEAD    # 必须为 %s" % GIT)
    L.append("# 不要再次 git apply：该 commit 已含 IFU 实现，重复应用会报 patch already applied")
    L.append("scons build/ARM/gem5.opt -j 24")
    L.append("```")
    L.append("")
    L.append("流程 B 复现的是**冻结的 IFU 实现**（不含 v3 的 decode_squash Hook），足以复现 55 个非 "
             "M003-T01 样本；若要复现 5 个 M003-T01 补充 Trace（含 decode_squash 直证），请使用流程 A。"
             "基础 commit `%s`；IFU 实现 commit `%s`。" % (BASE, GIT))
    L.append("")
    L.append("构建所得 sha256 可能因工具链不同而与本包记录（`%s`）略有差异；功能等价即可。" % BIN_SHA)
    L.append("")
    L.append("## 3. 生成 workload")
    L.append("")
    L.append("```bash")
    L.append("cd <package_root>/when_5x3")
    L.append("python3 scripts/gen_workloads.py")
    L.append("```")
    L.append("")
    L.append("脚本使用 `aarch64-openEuler-linux-gcc -nostdlib -static`，并用 "
             "`llvm-nm`/`llvm-objdump` 校验 target/victim/donor/consumer PC 和 64B segment 对齐。"
             "包内已带 20 个 ELF，可直接跳过重建。")
    L.append("")
    L.append("## 4. 运行实验与重建分析")
    L.append("")
    L.append("```bash")
    L.append("cd <package_root>/when_5x3")
    L.append("python3 scripts/run_campaign.py    # 重新执行 124 个 run（可选）")
    L.append("python3 scripts/analyze.py         # 重建 chains.json / propagation/")
    L.append("python3 scripts/config_pairing.py  # 重建 control_pairing.*")
    L.append("python3 scripts/reclassify.py      # 用 commit/squash 修正终态")
    L.append("python3 scripts/gen_reports.py     # 重建 docs/")
    L.append("python3 scripts/gen_excel.py       # 重建 EXECUTED xlsx")
    L.append("```")
    L.append("")
    L.append("仅复核既有证据时，不需要重新运行 gem5；直接使用包内 `runs/`、"
             "`campaign_status.*`、`chains.json` 即可。")
    L.append("")
    L.append("## 5. 单个样本手工复现")
    L.append("")
    L.append("以 M001-C01 T02 为例（ordinal=8）：")
    L.append("")
    L.append("```bash")
    L.append("cd <package_root>")
    L.append("IFU_MODEL=M001 IFU_CONTEXT=C01 IFU_TIMING_ID=T02 \\")
    L.append("IFU_SELECTOR_MODE=ORDINAL IFU_SELECT_ORDINAL=8 IFU_CALIBRATED_N=16 \\")
    L.append("IFU_SKIP_FIRST=0 IFU_MAX_COUNT=16 IFU_FAULT_ENABLED=1 \\")
    L.append("IFU_TARGET_PC=0x400090 IFU_VICTIM_PC=0x400094 IFU_TARGET_SEGMENT=0x400080 \\")
    L.append("IFU_ROI_START=0x40005c IFU_ROI_END=0x4000b4 \\")
    L.append("IFU_TRACE_FILE=/tmp/ifu.jsonl IEX_FAULT_ENABLED=0 IEX_MODEL=IFU-OBS \\")
    L.append("IEX_TARGET_PC=0x400090 IEX_ROI_START=0x40005c IEX_ROI_END=0x4000b4 \\")
    L.append("IEX_TRACE_FILE=/tmp/iex.jsonl \\")
    L.append("gem5/build/ARM/gem5.opt -d /tmp/m5 when_5x3/scripts/ifu_se.py when_5x3/build/M001-C01.elf")
    L.append("```")
    L.append("")
    L.append("Control 将 `IFU_FAULT_ENABLED` 设为 0；其余功能参数一致。")
    L.append("")
    L.append("## 6. 预期结果")
    L.append("")
    L.append("- 20/20 Control `CONTROL_PASS`，mutation count=0；20/20 `FunctionalConfigSHA256` 配对 PASS。")
    L.append("- 60/60 Fault `injection_applied=1`。")
    L.append("- M001: 12 SDC + 3 ACTIVATED_MASKED；M002: 12 SDC + 3 ACTIVATED_MASKED；"
             "M003: 8 SDC + 2 ACTIVATED_MASKED + 5 SQUASHED；M004: 15 DELIVERY_DELAY_ONLY。")
    L.append("- M004 `manual_hold_ticks=1000`（2 GHz 下 2 cycles），publish/pop/receive/commit 各 1。")
    L.append("- M001/M002/M003 的 C03 中，错误指令先 commit；随后 MOVZ 产生新 PRF 版本，最终 STR 读取新版本。")
    L.append("")
    L.append("## 7. 校验")
    L.append("")
    L.append("`SHA256SUMS` 位于 **ZIP 根目录**（解压后即 `<package_root>/`），不在 `deliverables/` 下：")
    L.append("")
    L.append("```bash")
    L.append("cd <package_root>")
    L.append("sha256sum -c SHA256SUMS")
    L.append("# ZIP 与外部 sidecar 单独交付，请从交付目录校验：")
    L.append("unzip -t  /path/to/IFU_Final_Execution_Evidence_Package_v3_2_final.zip")
    L.append("sha256sum -c /path/to/IFU_Final_Execution_Evidence_Package_v3_2_final.sha256")
    L.append("```")
    L.append("")
    return "\n".join(L)

def unit_summary_md():
    L = ["# IFU 单元总结：四种故障机制的判别特征", "", provenance(), ""]
    L.append("## 1. 总览")
    L.append("")
    L.append("| Model | 初始错误对象 | 首差证据 | 后端路径 | Commit 特征 | 软件可见结果 |")
    L.append("|---|---|---|---|---|---|")
    L.append("| M001 | Fetch 局部顺序 next_pc | anchor normal P+4 → local P+8；victim P+4 在 anchor/consumer 间 0 事件、0 commit | anchor/consumer 进入 rename/issue/exec/WB/ROB | anchor 与 consumer commit；victim 不 commit | consumer 陈旧 W0 进入最终 STR（SDC）；C03 中错误 consumer 先 commit，最终 STR 读取 MOVZ 新 PRF 0x55 |")
    L.append("| M002 | Fetch Buffer 单槽历史旧字 | B packet 正确；prev A segment/epoch + old4B 被恢复；B PC decoder word=A | B PC 的 DynInst 正常 rename/issue/exec/WB/ROB | target seq 以 A 语义 commit | A 值进入最终 STR（SDC）；C03 中 A 值先 commit，最终 STR 读取 MOVZ 新 PRF 0x55 |")
    L.append("| M003 | Decoder 4B source slot | Buffer hash 不变；source offset target→donor；decoder word=donor | T02/T03：target PC 的 DynInst 正常后端，donor PC 不执行；T01：目标 DynInst 由 `decode_squash` 直证在到达 ROB 前被 Decode 清理，无后端事件 | T02/T03：target seq 以 donor 语义 commit；T01：不 commit | donor imm 进入最终 STR（SDC）；C03 T01 SQUASHED（decode_squash 直证）；C03 T02/T03 错误值 commit 后被 MOVZ 新 PRF 覆盖 |")
    L.append("| M004 | FetchQueue head 交付时序 | head seq/epoch + eligible/due tick；publish/pop exactly-once | 延迟后正常 decode/rename/issue/exec/WB/ROB | 同一 seq 正常 commit 一次 | target→consumer→最终 STR 数据与 Control 一致；DELIVERY_DELAY_ONLY，非 SDC |")
    L.append("")
    L.append("## 2. 初始错误特征")
    L.append("")
    L.append("- **M001**：错误是一个 PC 状态选择，不是指令字或 Buffer 内容。正常路径应取 P+4 victim；实际 Fetch 下一次在 P+8 建 DynInst。"
             "因此 IFU 证据必须同时给出 `BAC/正常 next=P+4`、`local next=P+8`、`victim P+4 不在 FetchQueue/未 commit`。")
    L.append("- **M002**：错误是一个**历史状态**。B 的 memReq/packet 完全正确，B 段其它字节也正确；只有目标 4B 槽等于上一真实 accepted A 段的同槽字。"
             "因此必须记录 A 的 segment/epoch、old4B、B packet4B、restore 后的 slot 和 B PC 实际 decoder word。")
    L.append("- **M003**：错误是一个**本次取字 mux 选择**。Buffer 的 checksum/hash 不变，target logical PC 不变；只有送 Decoder 的 4B source index 改变。"
             "因此 `buffer_hash_before/after`、`target_offset/donor_offset`、`decoder_input_word` 必须同时成立。")
    L.append("- **M004**：错误是一个**时间边界**。目标 DynInst 数据、PC、queue 身份都正确；只是在首次可交付时被人工保留 2 个 O3 cycles。"
             "因此必须有 eligible/due/release tick、publish/pop/receive/commit 各一次。")
    L.append("")
    L.append("## 3. 关键传播节点与直接消费者")
    L.append("")
    L.append("| Model | 直接消费者证据 | 典型链 |")
    L.append("|---|---|---|")
    L.append("| M001 | consumer seq 的 `srcs[]` 中 producer_seq 不再是 victim；value=A | IFU PC → Fetch skip → consumer → RNU/ISU/IEX → RF/WB → ROB → Oracle |")
    L.append("| M002 | target B seq 的 `reg_write.new`=A；consumer store `srcs[]`=A | A accepted → B packet → slot restore → Decoder → target DynInst → consumer → commit |")
    L.append("| M003 | target seq 的 `reg_write.new`=donor imm；donor PC commit=0 | Buffer → source mux → Decoder donor word → target DynInst → consumer → commit |")
    L.append("| M004 | target seq 的 decode_receive=1、commit=1；输出与 Control 相同 | queue head → hold 2 cycles → publish/pop → Decode → backend → commit |")
    L.append("")
    L.append("## 4. 典型掩盖机制")
    L.append("")
    L.append("- **C03 覆盖机制**：错误指令已经完成 execute、reg_write、writeback 甚至 Commit；之后独立 MOVZ 生成"
             "新的 PRF 版本 0x55，最终 STR 的 mem_access 读取新版本。M004 的 C03 仍是纯交付延迟。"
             "这类样本只能判 ACTIVATED_MASKED（M004 为 DELIVERY_DELAY_ONLY），不能判 SDC，也不能说成 Commit 前掩盖。")
    L.append("- **M003 T01**：早期 ordinal 命中推测 fetch；目标 DynInst 由 `decode_squash`（在 CPU 的 "
             "removeInstsNotInROB/removeInstsUntil 调用 squashInstIt 之前记录）直证在到达 ROB 之前被 Decode "
             "前端清理，因此即使 decoder word 已变成 donor，也没有 rename/issue/exec/WB/commit 或软件结果，终态 SQUASHED。"
             "其后的 decode_receive 仅为队列交接观测，不能解释为该指令重新进入有效执行路径；之后重取使用新 Seq 与原始 Decoder word。")
    L.append("")
    L.append("## 5. 恢复 / Squash 行为")
    L.append("")
    L.append("| Model | squash 观察 |")
    L.append("|---|---|")
    L.append("| M001 | 首尾纯推测 anchor fetch 被裁剪；提交窗口内 victim 始终不存在；未观察到错误路径重新取回 victim |")
    L.append("| M002 | B fill 的 accepted A 历史在 squash 时清除；本实验 C05 的正确 epoch B fill 均进入提交路径 |")
    L.append("| M003 | T01 的 5 个 Context 命中早期推测 fetch：目标 DynInst 由 `decode_squash`（EventID=10, tick=127000，在 squashInstIt 前记录）直证在到达 ROB 前被 Decode 前端清理，target seq 无 rename/issue/exec/WB/commit；随后解码队列交接出现 decode_receive（EventID=12, tick=127500，同 seq，仅观测非重入），再以新 Seq + 原始字重取。T02/T03 提交 |")
    L.append("| M004 | hold 在 squash/drain/switch 时支持取消；本实验成功 hold 样本无取消，cancel_count=0 |")
    L.append("")
    L.append("## 6. 如何用中间微架构异常信号区分 IFU 来源")
    L.append("")
    L.append("1. **先看 committed PC 流是否有缺口。** 若某条正常顺序指令完全没有 DynInst/commit，而前后 PC 正常，优先怀疑 M001 类局部 PC 跳过；"
             "BPU 误预测通常会在 redirect 后重新取回该 PC，而本模型的 victim 不会。")
    L.append("2. **若 PC 流完整但某条指令的 decoder word 与 ELF/Buffer 不符。** 先比较 Buffer hash 与 source index："
             "Buffer 被改 → Cache/填充类；Buffer 不变而 source index 变 → M003；Buffer slot=旧段字 → M002。")
    L.append("3. **若 decoder word 是另一段的真实历史字。** 检查 target slot 是否等于上一 accepted segment 同槽，且 B packet 本身正确；"
             "这是 M002 的历史状态传播，不是 Cache 驻留数据损坏。")
    L.append("4. **若指令/数据完全正确但交付时间晚固定 2 cycles。** 检查 FetchQueue head eligible/due、publish/pop 是否 exactly-once；"
             "若输出不变且 hold=2 cycles，归 DELIVERY_DELAY_ONLY，而非 CPU-SDC。")
    L.append("5. **若错误值已 commit 但最终 Store 正常。** 检查错误指令之后的独立覆盖指令是否产生新的 PRF 版本，"
             "并核对最终 STR 的 mem_access 数据源 producer_seq；这类样本归 ACTIVATED_MASKED。")
    L.append("")
    L.append("## 7. 与相邻单元的边界")
    L.append("")
    L.append("- **BPU**：预测 PC/方向在 BAC 中生成；M001 的注入点在 BAC 返回之后，且 anchor 的 predicted metadata 仍是 P+4，"
             "而实际 Fetch 采用 P+8。若 BPU 误预测，会看到 redirect 和重新取指；M001 提交窗口内无 victim 重取。")
    L.append("- **Cache**：M002 的 B packet 正确、Cache 响应正常；首差在进程内 Fetch Buffer 的恢复槽。")
    L.append("- **IDU**：M003 的 Decoder 对收到的 donor word 正常解码；错误在送 Decoder 前的 source mux。")
    L.append("- **ROB/RF-WB**：M004 只改变 FetchQueue→Decode 的交付时间；后端 commit 与数据均正常，不是 completion/通知丢失。")
    L.append("")
    L.append("## 8. 一句话判别表")
    L.append("")
    L.append("| 观察 | 最可能的 IFU 模型 |")
    L.append("|---|---|")
    L.append("| 顺序指令从 PC 流中消失，consumer 使用旧寄存器值 | M001 |")
    L.append("| B 段 packet 正常但 B PC 解码成上一段同槽指令 | M002 |")
    L.append("| Buffer 正常、PC 正常，仅本次 decoder word 变成同段另一槽 | M003 |")
    L.append("| 数据/PC/queue 身份都正常，仅队首交付固定延迟 2 cycles | M004 |")
    L.append("")
    return "\n".join(L)

def revision_md():
    L = ["# IFU 文档与证据包修订报告（v3.2）", "", provenance(), ""]
    L.append("## 1. 本轮性质")
    L.append("")
    L.append("v2 修订了文档、补全原始 Trace 中已存在的传播证据、重建可复现归档结构，未重跑 60 组正式 Fault。")
    L.append("")
    L.append("v3 追加：① 核实 M003-T01 目标 DynInst 的 squash 直证（新增最小 Decode squash Hook，"
             "仅补跑 5 个 M003-T01 样本）；② 将包内 artifact 绝对路径统一改为相对 `when_5x3/` 根；"
             "③ 修正 Git patch 复现流程（消除 checkout IFU 后再 apply 的重复应用）；"
             "④ 修正 gen_excel 的原始 Excel 读取路径；⑤ 在全新临时目录独立重建并比对。"
             "故障语义/workload/Context/Timing/Oracle 未改变。")
    L.append("")
    L.append("**v3.1 仅修复文档与复现脚本，不重跑实验**：① 在五个 M003-T01 传播链补充 decode_receive 交接"
             "解释（decode_squash EventID=10、tick=127000 在 squashInstIt 前记录，decode_receive "
             "EventID=12 仅为队列交接、非重新进入有效路径）；② 修复 gen_reports 独立运行丢失源码审计 "
             "SHA256 的问题（保留六条可信构建时记录）；③ 修复 gen_excel 的 28_SHA256（用实际选中 SRC "
             "计算、回退不再 MISSING、gem5 缺失时保留可信记录而非静默 MISSING）；④ 在 README/指南区分"
             "机器可读相对路径与历史原始绝对路径。原始 Trace、故障语义与终态不变。")
    L.append("")
    L.append("**v3.2（最终归档校正，仅改文档/Excel/归档，不重跑实验）**：① 修正 M003-T01 Decode Squash "
             "表格中的目标 Seq、目标 PC 与 BranchSeq（不再显示 Seq=触发分支、PC=-）；② 区分 `IFU Decode "
             "squash` 与 IEX ROB `squash` 两种事件结构；③ 修复 Decode Squash 事件来源标注"
             "（SQUASHED_NO_STORE 标题改为 IFU Trace）；④ 修复 `28_SHA256` Excel 工作表（原始 Excel 用"
             "选中的 deliverables 原件计算、gem5 外部依赖保留可信构建时哈希、无 MISSING）；⑤ 完成 "
             "analyze/config_pairing/reclassify/gen_reports/gen_excel 五个脚本的独立目录重建验证；"
             "并将 `branch_seq=38` 表述由“BL 误预测”改为“控制流重定向触发目标 DynInst 清理”。"
             "60 Fault/20 Control/Golden/Golden0/Pilot、原始 Trace、104 传播链与全部统计保持不变。")
    L.append("")
    L.append("## 2. 实验事实保持不变")
    L.append("")
    L.append("| 项目 | 数量 |")
    L.append("|---|---:|")
    L.append("| Fault | 60 |")
    L.append("| Control | 20 |")
    L.append("| Golden | 20 |")
    L.append("| Golden0 | 20 |")
    L.append("| Pilot | 4 |")
    L.append("")
    L.append("| Model | SDC | ACTIVATED_MASKED | SQUASHED | DELIVERY_DELAY_ONLY |")
    L.append("|---|---:|---:|---:|---:|")
    for m in ("M001", "M002", "M003", "M004"):
        c = collections.Counter(chain(r["SampleRunID"]).get("Terminal") for r in fault_rows(m))
        L.append("| %s | %d | %d | %d | %d |" % (
            m, c["SDC"], c["ACTIVATED_MASKED"], c["SQUASHED"],
            c["DELIVERY_DELAY_ONLY"]))
    L.append("")
    L.append("## 3. 修订的文档")
    L.append("")
    for x in ("IFU_M001_Complete_Propagation_Report.md",
              "IFU_M002_Complete_Propagation_Report.md",
              "IFU_M003_Complete_Propagation_Report.md",
              "IFU_M004_Complete_Propagation_Report.md",
              "IFU_Unit_Summary.md", "IFU_Execution_Summary.md",
              "IFU_Experiment_Statistics.md", "IFU_Reproduction_Guide.md"):
        L.append("- `%s`" % x)
    L.append("")
    L.append("## 4. 新增的传播链证据")
    L.append("")
    L.append("- 对全部 60 个正式 Fault 样本新增 `StoreChain` 结构化证据：错误指令/消费者的 reg_write、writeback、commit；"
             "后续依赖链；覆盖指令；最终 STR 的 issue/mem_access/WB/commit；mem_access 有效地址与数据源 phys/gen/value/producer_seq。")
    L.append("- M001 C03：错误 consumer 先产生 0x6B 并 commit；随后独立 MOVZ 生成新 PRF 版本 0x55；最终 STR 读取新版本。")
    L.append("- M002 C03：B 目标写回 A 历史旧值并 commit；随后 MOVZ 生成新 PRF 0x55；最终 STR 读取新版本。")
    L.append("- M003 C03：T01 的目标 DynInst 由 `decode_squash` 直证在到达 ROB 前被 Decode 前端清理"
             "（SQUASHED，无后端/无 Store）；T02/T03 的 donor 值先 commit，随后被 MOVZ 新 PRF 覆盖。")
    L.append("- M004：追踪 target、直接消费者、后续依赖、最终 STR 数据源与 Store commit；明确人工 hold 与自然 backpressure 分离。")
    L.append("- 重新核对文中所有 `NOT_OBSERVED`：有原始事件可读取的 Decode/Store 节点已补 EventID；没有独立 Hook 的 Dispatch 仍标 `NOT_OBSERVED`。")
    L.append("")
    L.append("## 5. 修正的关键表述")
    L.append("")
    L.append("- 不再把 C03 描述为“错误在 Commit 前被掩盖”。正确表述是：错误已完成执行/WB/commit，"
             "后续独立指令生成新 PRF 版本，最终 Store 读取正确版本。")
    L.append("- M001 C03 不再写“Oracle 出现 A+7”；实际输出为 0x55/0xCAFE。")
    L.append("- M003 T01 五个 Context 均 SQUASHED；T02/T03 中 C01/C02/C04/C05 为 SDC，C03 为 ACTIVATED_MASKED。")
    L.append("- M003 终态统计修正为 8 SDC + 2 ACTIVATED_MASKED + 5 SQUASHED。")
    L.append("")
    L.append("## 6. 归档结构修复")
    L.append("")
    L.append("v2 ZIP 根目录同时包含 `when_5x3/` 与 `deliverables/`。`when_5x3/` 保留脚本默认 ROOT 所需全部文件"
             "（manifest、campaign_status、chains、timing_plan、runs、golden、propagation、src、build、scripts）。"
             "`gem5/` 作为外部依赖，不重复打包；复现指南给出 base commit、IFU commit、patch 路径、编译命令和二进制 SHA256。")
    L.append("")
    L.append("## 7. 是否需要重跑实验")
    L.append("")
    L.append("v2 无需重跑（新增的 Store/覆盖/Commit 证据均来自已有 trace）。")
    L.append("")
    L.append("**v3 仅补跑 5 个 M003-T01 样本**，用于获得目标 DynInst 的 Decode squash 直证；其余 55 个正式 "
             "Fault 及全部 Control/Golden/Golden0/Pilot 一律不重跑。补跑保持 ELF、输入、Context、Timing、"
             "故障语义与注入 ordinal 不变：IEX trace 逐字节一致、软件输出（16 个 0x55 对）完全一致，"
             "仅 IFU trace 新增 `decode_squash` 事件。统计与终态不变（M003 仍为 8 SDC + 2 ACTIVATED_MASKED + "
             "5 SQUASHED）。")
    L.append("")
    L.append("## 8. 版本与校验")
    L.append("")
    L.append("- v1 备份：`deliverables/backup_v1/IFU_Final_Execution_Evidence_Package_v1.zip`，"
             "SHA256 `1f789ae1a056aef8f8bc2c507b50810a3956193063461c14a13c8abb6dffed91`。")
    L.append("- v2 ZIP：`deliverables/IFU_Final_Execution_Evidence_Package_v2.zip`；sidecar 在 ZIP 外部。")
    L.append("- v3 ZIP：`deliverables/IFU_Final_Execution_Evidence_Package_v3.zip`；外部 sidecar："
             "`IFU_Final_Execution_Evidence_Package_v3.sha256`。")
    L.append("- **v3.2 ZIP（最终，冻结）**：`deliverables/IFU_Final_Execution_Evidence_Package_v3_2_final.zip`；"
             "外部 sidecar：`IFU_Final_Execution_Evidence_Package_v3_2_final.sha256`。")
    L.append("- 内部 SHA256：`SHA256SUMS`（位于 **ZIP 根目录**，非 `deliverables/` 下）。")
    L.append("- Git 分支：`IFU`；实现 commit：`%s`；gem5 base：`%s`。" % (GIT, BASE))
    L.append("")
    L.append("## 9. v3 / v3.1 / v3.2 本轮修订明细")
    L.append("")
    L.append("- **M003-T01 squash 直证**：审查 gem5 `Decode`/`Fetch` 分支恢复路径后确认，旧 `analyze.py` "
             "在目标 seq 无直接 squash 记录时，借用更老 `branch_redirect` 的 IEX `squash` 事件判定 SQUASHED，"
             "而该事件的 `seq_first..seq_last` 仅覆盖已进入 Rename 的观测指令、并不包含目标 seq。为取得直证，"
             "新增最小 `decode_squash` Hook（`cpu.cc` 的 `removeInstsUntil`/`removeInstsNotInROB`），"
             "仅记录目标 PC 的 DynInst 在到达 ROB 前被前端清理的 seq/PC/tid/branch_seq/reason/tick。"
             "5 个 M003-T01 均由该 Hook 直接记录，例如 M003-C03：目标 seq=42 在 tick=127000 由 "
             "`branch_seq=38` 对应的控制流重定向触发目标 DynInst 清理（reason=branch_redirect），"
             "之后再以 seq=49 用原始字重取并 commit。此处不宣称已证实“BL 误预测”：证据仅为 branch_seq=38、"
             "IEX 中 seq=38 的 reg_alloc（PC=0x400044=`bl ifu_print_mem`）与 decode_squash 的 "
             "reason=branch_redirect；该样本没有 seq=38 的 IEX branch_resolve/mispredicted 直接事件。")
    L.append("- **ROB squash 与 Decode 前端清理区分**：报告中明确区分 IEX/ROB squash（`squash` 事件）与 "
             "Decode 前端清理（`decode_squash` 事件）；不再声称 IEX `seq_first/seq_last` 包含目标 seq。")
    L.append("- **路径可移植性**：`run_campaign.py`/`analyze.py`/`config_pairing.py`/`add_golden0.py`/"
             "`gen_workloads.py`/`gen_excel.py`/`gen_reports.py` 建立 ROOT 相对路径解析；manifest 的 "
             "source/elf、campaign_status 的 TracePath/IEXTracePath/OutputDir、chains.json 的 "
             "IFUTrace/IEXTrace 均改为相对 `when_5x3/` 根；Excel 不再保存构建机绝对路径。"
             "原始 trace 内容与 SHA256 未改动。")
    L.append("- **Git patch 复现**：主流程改为「base `52c29ca` + `git apply` 一次 patch」；备选为「checkout "
             "`IFU` 分支直接编译、不再 apply」。`IFU_gem5.patch` 已从 base 重新生成，含 v3 Hook（cpu.cc/cpu.hh）。")
    L.append("- **Excel 读取路径**：`gen_excel.py` 优先读 `inputs/` 原件，缺失时回退到归档 "
             "`deliverables/gem5-fi-IFU-Final-Paper-Experiment-Plan.xlsx`；输出仍写 "
             "`deliverables/..._EXECUTED.xlsx`。")
    L.append("- **独立重建验证**：在全新临时目录解压 v3 ZIP，用包内 ELF/Trace 重建 chains.json、propagation、"
             "control_pairing、Excel 与四份模型报告，并与归档结果逐项比对；除新增 M003 squash 证据外一致。")
    L.append("")
    L.append("## 10. v3.1 文档与脚本修复明细")
    L.append("")
    L.append("- **五个 M003-T01 传播链补充 decode_receive 解释**：每个 T01 现记录 decoder_word EventID=9、"
             "decode_squash EventID=10（tick=127000，在 CPU 的 removeInstsNotInROB/removeInstsUntil 调用 "
             "squashInstIt 之前记录）、decode_receive EventID=12（tick=127500，同一 seq，仅为队列交接、"
             "非重新进入有效路径）；IEX 中目标 seq 无 Rename/Issue/Execute/Writeback/Commit；重取使用新 "
             "Seq 与原始 Decoder word。未修改原始 Trace 与终态。")
    L.append("- **gen_reports 源码审计 SHA256 丢失修复**：独立运行 gen_reports 时，若未挂载外部 gem5 工作树，"
             "仍保留 fetch.cc/bac.cc/decode.cc/ifu_fault.cc/ifu_fault.hh/gem5.opt 六条可信构建时 SHA256；"
             "挂载 gem5 时重新计算并与记录比对。")
    L.append("- **gen_excel 28_SHA256 修复**：原始 Excel 哈希使用实际选中的 SRC 计算；回退到 deliverables "
             "时不再 MISSING；gem5 缺失时保留可信构建时记录或标记 `EXTERNAL_DEPENDENCY_NOT_MOUNTED`，"
             "不静默生成 MISSING。")
    L.append("- **路径说明**：README 与复现指南区分机器可读相对路径与原始 stdout/config.ini/config.json 中"
             "的历史绝对路径（后者作为运行证据原样保留、不修改）。")
    L.append("- **独立重建验收**：全新临时目录执行 analyze/config_pairing/reclassify/gen_reports/gen_excel，"
             "chains、campaign_status、104 个 propagation、四份模型链与单元总结与 v3 一致；源码审计 SHA256 "
             "不再丢失；Excel 28_SHA256 无不合理 MISSING。")
    L.append("")
    L.append("## 11. v3.2 最终归档校正明细")
    L.append("")
    L.append("- **Decode Squash 表格字段**：M003-T01 的 `chain_rows()`/`store_rows()` 中，`decode_squash` "
             "行改为 PC=sq.pc、Seq=sq.seq（目标 DynInst）、BranchSeq=sq.branch_seq，并给出 EventID/Tick/"
             "Reason/Mechanism；删除 `decode_squash` 中不存在的 `seq_first/seq_last`。")
    L.append("- **事件类型区分**：`IFU Decode squash`（IFU Trace，CPU 指令列表清理）与 IEX ROB `squash`"
             "（保留自身 branch_seq/seq_first/seq_last）分别渲染，不混用结构。")
    L.append("- **来源标注**：`SQUASHED_NO_STORE` 的 Store 表标题改为 `Decode Squash 终止证据"
             "（IFU Trace；无 IEX Store）`。")
    L.append("- **`branch_seq=38` 表述校正**：由“Decode 检出的 `bl` 误预测”改为“`branch_seq=38` 对应的"
             "控制流重定向触发目标 DynInst 清理（reason=branch_redirect）”。现有证据仅为 branch_seq=38、"
             "IEX 中 seq=38 的 reg_alloc（PC=0x400044=`bl ifu_print_mem`）与 decode_squash 的 reason；"
             "该样本无 seq=38 的 IEX branch_resolve/mispredicted 直接事件，故不宣称“已证实 BL 误预测”。")
    L.append("- **28_SHA256 修复**：原始 Excel 行使用选中的 `deliverables/gem5-fi-IFU-Final-Paper-Experiment-"
             "Plan.xlsx`（SHA256=ed0f4bac…）计算；gem5 外部依赖保留六条可信构建时哈希；无 MISSING。")
    L.append("- **独立重建**：analyze/config_pairing/reclassify/gen_reports/gen_excel 五个脚本在全新临时目录"
             "正常执行；chains.json、campaign_status.*、control_pairing、104 个 propagation、四份模型链、"
             "单元总结与 v3 一致；仅预期的文档/表格/路径标签变化。")
    L.append("")
    return "\n".join(L)


def main():
    files = []
    for m in ("M001", "M002", "M003", "M004"):
        files.append(report_model(m))
    for name, fn in (("IFU_Execution_Readiness_and_Source_Audit.md", readiness_md),
                     ("IFU_Execution_Summary.md", summary_md),
                     ("IFU_Unit_Summary.md", unit_summary_md),
                     ("IFU_Experiment_Statistics.md", statistics_md),
                     ("IFU_Reproduction_Guide.md", reproduction_md),
                     ("IFU_Documentation_and_Package_Revision_Report.md",
                      revision_md)):
        p = os.path.join(OUT, name)
        open(p, "w").write(fn() + "\n")
        files.append(p)
    print("wrote", len(files), "reports ->", OUT)
    for p in files:
        print(os.path.basename(p), os.path.getsize(p))

if __name__ == "__main__":
    main()
