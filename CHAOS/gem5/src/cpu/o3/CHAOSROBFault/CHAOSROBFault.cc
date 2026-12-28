// CHAOSROBFault.cc — ROB/Commit unit formal fault-injection experiment
// (ROB-M001..M005). See CHAOSROBFault.hh for the architecture contract and
// the per-model semantics. Deterministic event selection is N/A_DETERMINISTIC
// (no PRNG): countOnly counts eligible events, the driver picks K=ceil(p*N)
// and reruns with eventsToSkip=K-1.

#include "cpu/o3/CHAOSROBFault/CHAOSROBFault.hh"

#include <iostream>
#include <sstream>

#include "arch/arm/isa.hh"           // ArmISA::ISA (X19 flatten static_cast)
#include "arch/arm/pcstate.hh"       // ArmISA::PCState (npc() for M004)
#include "arch/arm/regs/int.hh"      // ArmISA::int_reg::X19 / X21
#include "base/logging.hh"
#include "base/output.hh"            // simout.create / OutputStream
#include "cpu/o3/cpu.hh"             // o3::CPU: o3Commit(), physRegFile()
#include "cpu/o3/dyn_inst.hh"        // DynInst accessors
#include "cpu/o3/rename_map.hh"      // UnifiedRenameMap (M002 committed map)
#include "cpu/o3/rob.hh"             // ROB: findInst (M005 child)
#include "debug/CHAOSROBFault.hh"
#include "params/CHAOSROBFault.hh"
#include "sim/cur_tick.hh"           // curTick()
#include "sim/eventq.hh"             // EventFunctionWrapper (M001 release)
#include "sim/faults.hh"             // NoFault
#include "sim/sim_exit.hh"           // registerExitCallback

namespace gem5
{

CHAOSROBFault::CHAOSROBFault(const CHAOSROBFaultParams &p)
    : SimObject(p),
      cpu(p.cpu),
      mode(stringToMode(p.model)),
      count_only(p.countOnly),
      events_to_skip(p.eventsToSkip),
      target_pc(p.targetPc),
      target_op(p.targetOp),
      delay_cycles(p.delayCycles),
      alt_pc(p.altPc),
      child_seq(p.childSeq),
      child_pc(p.childPc),
      write_log(p.writeLog)
{
    if (write_log) {
        log_stream = simout.create(p.traceFile, false, true);
        if (!log_stream || !log_stream->stream())
            panic("CHAOSROBFault: could not open trace file %s",
                  p.traceFile.c_str());
        *(log_stream->stream())
            << "# event_id,parent_event_id,model,event_type,tid,seq,tick,"
               "pc,op,detail\n";
    }
    // End-of-sim summary: emit CHAOS_CLIP_ELIGIBLE_COUNT=<n> on stdout so the
    // prescan driver can parse N, plus a terminal event in the trace.
    registerExitCallback([this]() { finalSummary(); });
}

CHAOSROBFault::~CHAOSROBFault() {}

CHAOSROBFault::Mode
CHAOSROBFault::stringToMode(const std::string &s)
{
    if (s == "m001") return Mode::M001;
    if (s == "m002") return Mode::M002;
    if (s == "m003") return Mode::M003;
    if (s == "m004") return Mode::M004;
    if (s == "m005") return Mode::M005;
    panic("CHAOSROBFault: unknown model '%s'", s.c_str());
}

const char *
CHAOSROBFault::modeToString() const
{
    switch (mode) {
      case Mode::M001: return "m001";
      case Mode::M002: return "m002";
      case Mode::M003: return "m003";
      case Mode::M004: return "m004";
      case Mode::M005: return "m005";
    }
    return "unknown";
}

void
CHAOSROBFault::startup()
{
    SimObject::startup();
    auto *o3 = dynamic_cast<o3::CPU *>(cpu);
    if (!o3) {
        warn("CHAOSROBFault: cpu is not an O3CPU; injector disabled.\n");
        return;
    }
    o3cpu = o3;
    o3cpu->o3Commit().setChaosROBFault(this);
    // round 2: also expose on the CPU so the cross-module *observers*
    // (getArchReg / Fetch / ROB::doSquash / Rename / IEW::squash) can reach it.
    o3cpu->setChaosROBFault(this);
}

bool
CHAOSROBFault::isTargetEvent(const o3::DynInst *inst, Addr pc) const
{
    if (!inst) return false;
    if (target_pc != 0 && pc != target_pc) return false;
    if (!target_op.empty()) {
        const std::string name = inst->staticInst->getName();
        if (name.find(target_op) == std::string::npos) return false;
    }
    return true;
}

uint64_t
CHAOSROBFault::traceEvent(uint64_t parent, const std::string &type,
                          ThreadID tid, const o3::DynInst *inst,
                          const std::string &detail)
{
    const uint64_t eid = nextEventId();
    if (write_log && log_stream && log_stream->stream()) {
        std::ostringstream oss;
        oss << eid << "," << parent << "," << modeToString() << ","
            << type << "," << (int)tid << ",";
        if (inst) {
            oss << inst->seqNum << "," << curTick() << ","
                << std::hex << inst->pcState().instAddr() << std::dec << ","
                << inst->staticInst->getName();
        } else {
            oss << "-1," << curTick() << ",0,";
        }
        oss << "," << detail << "\n";
        *(log_stream->stream()) << oss.str();
        log_stream->stream()->flush();
    }
    return eid;
}

// ---- M001 ---------------------------------------------------------------

bool
CHAOSROBFault::maybeDelayCanCommit(const o3::DynInstPtr &inst)
{
    if (mode != Mode::M001 || !inst) return false;
    const Addr pc = inst->pcState().instAddr();
    if (!isTargetEvent(inst.get(), pc)) return false;

    ++eligible_seen;
    if (count_only) {
        traceEvent(0, "eligible", inst->threadNumber, inst.get(),
                   "ordinal=" + std::to_string(eligible_seen) +
                       ";cancommit_held=false");
        return false;
    }
    if (injected) return false;
    if (eligible_seen != events_to_skip + 1) return false;

    injected = true;
    pending_inst = inst;
    pending_tid = inst->threadNumber;
    pending_seq = inst->seqNum;
    pending_pc = pc;
    pending_active = true;
    pending_released = false;

    const Tick due = cpu->clockEdge(Cycles(delay_cycles));
    inject_event_id = traceEvent(0, "inject_m001", pending_tid, inst.get(),
        "before_cancommit=false;delay_cycles=" +
            std::to_string(delay_cycles) + ";due_tick=" +
            std::to_string(due) + ";rob_member=" +
            (inst->isInROB() ? "1" : "0"));

    EventFunctionWrapper *ev = new EventFunctionWrapper(
        [this] { m001Release(); }, "CHAOSROBFault_m001_release", true,
        Event::CPU_Tick_Pri);
    cpu->schedule(ev, due);
    return true;
}

void
CHAOSROBFault::m001Release()
{
    if (!pending_active || pending_released) return;
    pending_released = true;  // exactly-once (success or cancel)

    // If a head-stall window was still open, close it now (the delay has
    // ended by construction — either by release or by cancel).
    if (m001_stall_active) {
        m001_stall_active = false;
        traceEvent(inject_event_id, "m001_head_stall_end", pending_tid,
                   pending_inst.get(),
                   "stall_end_tick=" + std::to_string(curTick()) +
                       ";stall_end_reason=release_or_cancel");
    }

    if (!pending_inst || pending_inst->isSquashed() ||
        pending_inst->isCompleted() || !pending_inst->isInROB()) {
        std::string reason;
        if (!pending_inst) reason = "null_inst";
        else if (pending_inst->isSquashed()) reason = "squashed";
        else if (pending_inst->isCompleted()) reason = "already_completed";
        else reason = "not_in_rob";
        traceEvent(inject_event_id, "cancel_m001", pending_tid,
                   pending_inst.get(),
                   "cancel_reason=" + reason +
                       ";cancommit_before=" +
                       (pending_inst && pending_inst->readyToCommit() ? "1"
                                                                     : "0"));
        pending_active = false;
        return;
    }

    const bool cancommit_before = pending_inst->readyToCommit();
    pending_inst->setCanCommit();
    traceEvent(inject_event_id, "release_m001", pending_tid,
               pending_inst.get(),
               "release_tick=" + std::to_string(curTick()) +
                   ";cancommit_before=" + (cancommit_before ? "1" : "0") +
                   ";cancommit_after=true");
    pending_active = false;
}

// ---- M002 ---------------------------------------------------------------

PhysRegIdPtr
CHAOSROBFault::maybeSubstituteCommitTag(ThreadID tid, o3::DynInst *head,
                                        int idx, PhysRegIdPtr orig,
                                        o3::UnifiedRenameMap *map)
{
    if (mode != Mode::M002 || !head || !map) return orig;
    const Addr pc = head->pcState().instAddr();
    if (!isTargetEvent(head, pc)) return orig;
    if (idx != 0) return orig;  // only the primary destination (X0)

    ++eligible_seen;
    if (count_only) {
        traceEvent(0, "eligible", tid, head,
                   "ordinal=" + std::to_string(eligible_seen) +
                       ";dest_x0_phys=" + std::to_string(orig->index()));
        return orig;
    }
    if (injected) return orig;
    if (eligible_seen != events_to_skip + 1) return orig;

    // Read X19's current committed mapping = Palt, and the intended Pnew.
    PhysRegIdPtr pnew = orig;
    // The FLAT index of an architectural register is NOT its arch index (on
    // AArch64 X16..X31 alias the banked AArch32 flat slots); flatten X19 via
    // the ISA exactly like CPU::getArchReg does (reg.flatten(*isa) ->
    // commitRenameMap.lookup), so Palt is X19's real committed phys reg.
    const RegId x19 = gem5::ArmISA::int_reg::X19.flatten(
        *o3cpu->tcBase(tid)->getIsaPtr());
    PhysRegIdPtr palt = map->lookup(x19);
    PhysRegIdPtr old_x0 = map->lookup(head->flattenedDestIdx(0));

    const uint64_t val_pnew = o3cpu->physRegFile().getReg(pnew);
    const uint64_t val_palt = o3cpu->physRegFile().getReg(palt);

    // Safety gate: Palt must be X19's committed mapping and Pnew != Palt.
    if (!palt || palt == pnew) {
        traceEvent(0, "block_m002", tid, head,
                   "reason=palt_invalid;x19_phys=" +
                       std::to_string(palt ? palt->index() : -1));
        return orig;
    }

    injected = true;
    inject_event_id = traceEvent(0, "inject_m002", tid, head,
        "committed_x0_before=" + std::to_string(old_x0->index()) +
            ";planned_pnew=" + std::to_string(pnew->index()) +
            ";pnew_val=" + std::to_string(val_pnew) +
            ";published_palt=" + std::to_string(palt->index()) +
            ";palt_val=" + std::to_string(val_palt) +
            ";x19_arch=19");

    return palt;  // commit map[X0] will be published as Palt
}

// ---- M003 ---------------------------------------------------------------

bool
CHAOSROBFault::maybeSuppressBrk(ThreadID tid, o3::DynInst *head)
{
    if (mode != Mode::M003 || !head) return false;
    const Addr pc = head->pcState().instAddr();
    if (!isTargetEvent(head, pc)) return false;

    // Only suppress an actual SoftwareBreakpoint (never other sync/async).
    // NOTE: ArmFaultVals<SoftwareBreakpoint>::vals.name == "Software Breakpoint"
    // (with a space), so match on that exact FaultName.
    Fault pending = head->getFault();
    if (pending == NoFault) return false;
    if (pending->name() != std::string("Software Breakpoint")) return false;

    ++eligible_seen;
    if (count_only) {
        traceEvent(0, "eligible", tid, head,
                   "ordinal=" + std::to_string(eligible_seen) +
                       ";fault=" + std::string(pending->name()));
        return false;
    }
    if (injected) return false;
    if (eligible_seen != events_to_skip + 1) return false;

    injected = true;
    inject_event_id = traceEvent(0, "inject_m003", tid, head,
        "pending_fault_before=" + std::string(pending->name()) +
            ";fault_cleared_to=nofault");
    head->getFault() = NoFault;
    return true;
}

// ---- M004 ---------------------------------------------------------------

bool
CHAOSROBFault::maybeSubstituteRedirectPc(ThreadID tid,
                                         const o3::DynInstPtr &mispredict,
                                         PCStateBase *out_pc)
{
    if (mode != Mode::M004 || !mispredict || !out_pc) return false;
    const Addr pc = mispredict->pcState().instAddr();
    if (!isTargetEvent(mispredict.get(), pc)) return false;

    ++eligible_seen;
    if (count_only) {
        traceEvent(0, "eligible", tid, mispredict.get(),
                   "ordinal=" + std::to_string(eligible_seen) +
                       ";actual_pc=" + std::to_string(out_pc->instAddr()));
        return false;
    }
    if (injected) return false;
    if (eligible_seen != events_to_skip + 1) return false;

    const Addr actual = out_pc->instAddr();
    // Full PCState of the correct recovery target BEFORE substitution.
    auto *arm_pc = dynamic_cast<ArmISA::PCState *>(out_pc);
    const Addr actual_npc = arm_pc ? arm_pc->npc() : 0;
    if (alt_pc == 0 || alt_pc == actual) {
        traceEvent(0, "block_m004", tid, mispredict.get(),
                   "reason=alt_invalid;alt_pc=" + std::to_string(alt_pc));
        return false;
    }

    const Addr pred_npc = pc + 4;  // AArch64: npc = pc + 4
    const Addr alt_npc = alt_pc + 4;

    injected = true;
    inject_event_id = traceEvent(0, "inject_m004", tid, mispredict.get(),
        "pred_pc=" + std::to_string(pc) +
            ";pred_npc=" + std::to_string(pred_npc) +
            ";actual_pc=" + std::to_string(actual) +
            ";actual_npc=" + std::to_string(actual_npc) +
            ";alt_pc=" + std::to_string(alt_pc) +
            ";alt_npc=" + std::to_string(alt_npc));

    out_pc->set(alt_pc);  // full PCState: keeps AArch64 mode/EL, rewrites npc
    return true;
}

// ---- M005 ---------------------------------------------------------------

InstSeqNum
CHAOSROBFault::maybeExtendCutoff(ThreadID tid, InstSeqNum normal_cutoff)
{
    if (mode != Mode::M005) return normal_cutoff;

    // Branch is the instruction at the normal cutoff (mispredict: not
    // includeSquashInst, so branch.seq == cutoff). Child is seq+1.
    o3::ROB *rob = o3cpu->o3Commit().rob;
    const o3::DynInstPtr branch = rob->findInst(tid, normal_cutoff);
    if (!branch) return normal_cutoff;
    if (!branch->isControl()) return normal_cutoff;

    const Addr pc = branch->pcState().instAddr();
    if (!isTargetEvent(branch.get(), pc)) return normal_cutoff;

    const InstSeqNum cseq = (child_seq != 0) ? child_seq
                                             : normal_cutoff + 1;
    const o3::DynInstPtr child = rob->findInst(tid, cseq);

    // Frozen eligible predicate requires the child at branch.seq+1 to be the
    // specified first-wrong-path MOV X20,X21. A branch whose mispredict wrong
    // path is the taken side has branch.seq+1 == MOV X5,X20 (a different
    // instruction), so it is NOT eligible. Gate BEFORE ++eligible_seen so such
    // branches do not inflate N. (childPc==0 => no gate, legacy behavior.)
    if (child_pc != 0 &&
        (!child || child->pcState().instAddr() != child_pc)) {
        return normal_cutoff;
    }

    ++eligible_seen;
    if (count_only) {
        traceEvent(0, "eligible", tid, branch.get(),
                   "ordinal=" + std::to_string(eligible_seen) +
                       ";branch_seq=" + std::to_string(normal_cutoff) +
                       ";child_seq=" + std::to_string(cseq) +
                       ";child_pc=" + std::to_string(
                           child ? child->pcState().instAddr() : 0));
        return normal_cutoff;
    }
    if (injected) return normal_cutoff;
    if (eligible_seen != events_to_skip + 1) return normal_cutoff;

    bool child_ok = child && !child->isSquashed() && child->isExecuted() &&
                    child->getFault() == NoFault && child->readyToCommit();
    if (!child_ok) {
        traceEvent(0, "block_m005", tid, branch.get(),
            "reason=child_not_ready;child_seq=" + std::to_string(cseq) +
                ";child_found=" + (child ? "1" : "0"));
        return normal_cutoff;
    }

    injected = true;
    m005_child_seq = cseq;
    inject_event_id = traceEvent(0, "inject_m005", tid, branch.get(),
        "branch_seq=" + std::to_string(normal_cutoff) +
            ";child_seq=" + std::to_string(cseq) +
            ";cutoff_before=" + std::to_string(normal_cutoff) +
            ";cutoff_after=" + std::to_string(cseq) +
            ";child_op=" + child->staticInst->getName());
    return cseq;
}

// ==== passive trace observers (read-only) ================================

void
CHAOSROBFault::observeCommitHead(ThreadID tid, const o3::DynInst *head)
{
    if (mode != Mode::M001) return;
    if (!pending_active || pending_released) return;
    if (tid != pending_tid) return;

    const Tick now = curTick();
    const InstSeqNum head_seq = head ? head->seqNum : -1;
    const bool head_ready = head ? head->readyToCommit() : false;

    // Per-cycle head snapshot (deduped on tick+seq so the top-of-cycle pass
    // and the commit-loop pass don't double-record the same state).
    if (m001_last_snap_tick != now || m001_last_head_seq != head_seq) {
        m001_last_snap_tick = now;
        m001_last_head_seq = head_seq;
        traceEvent(inject_event_id, "m001_pending_head_snapshot", tid,
                   pending_inst.get(),
                   "head_seq=" + std::to_string(head_seq) +
                       ";head_pc=" +
                       std::to_string(head ? head->pcState().instAddr() : 0) +
                       ";head_cancommit=" + (head_ready ? "1" : "0") +
                       ";rob_empty=" + (head ? "0" : "1") +
                       ";target_reached=" +
                       (head && head->seqNum == pending_seq ? "1" : "0"));
    }

    if (!head) return;  // ROB empty — target not resident (retired/squashed?)

    // Target reached the ROB head?
    if (head->seqNum == pending_seq) {
        if (!m001_head_reached) {
            m001_head_reached = true;
            traceEvent(inject_event_id, "m001_head_reached", tid,
                       pending_inst.get(),
                       "head_seq=" + std::to_string(head->seqNum) +
                           ";head_pc=" +
                           std::to_string(head->pcState().instAddr()) +
                           ";head_cancommit=" + (head_ready ? "1" : "0"));
        }
        if (!head_ready && !m001_stall_active) {
            m001_stall_active = true;
            traceEvent(inject_event_id, "m001_head_stall_begin", tid,
                       pending_inst.get(),
                       "head_seq=" + std::to_string(head->seqNum) +
                           ";stall_begin_tick=" + std::to_string(now) +
                           ";cancommit=false");
        } else if (head_ready && m001_stall_active) {
            m001_stall_active = false;
            traceEvent(inject_event_id, "m001_head_stall_end", tid,
                       pending_inst.get(),
                       "head_seq=" + std::to_string(head->seqNum) +
                           ";stall_end_tick=" + std::to_string(now) +
                           ";cancommit=true");
        }
    }
}

void
CHAOSROBFault::observeM001Commit(ThreadID tid, InstSeqNum seq)
{
    if (mode != Mode::M001) return;
    if (seq != pending_seq) return;
    if (m001_target_committed) return;
    m001_target_committed = true;

    if (m001_stall_active) {
        m001_stall_active = false;
        traceEvent(inject_event_id, "m001_head_stall_end", tid,
                   pending_inst.get(),
                   "stall_end_tick=" + std::to_string(curTick()) +
                       ";stall_end_reason=target_commit");
    }
    traceEvent(inject_event_id, "m001_target_commit", tid, pending_inst.get(),
               "seq=" + std::to_string(seq) +
                   ";commit_tick=" + std::to_string(curTick()) +
                   ";head_reached=" + (m001_head_reached ? "1" : "0") +
                   ";released=" + (pending_released ? "1" : "0"));
}

void
CHAOSROBFault::observeArchRead(ThreadID tid, const RegId &flat_reg,
                               PhysRegIdPtr phys, RegVal val)
{
    if (mode != Mode::M002) return;
    if (!injected) return;
    if (flat_reg.classValue() != IntRegClass || flat_reg.index() != 0)
        return;  // only X0 committed-map reads
    traceEvent(inject_event_id, "arch_read_x0_m002", tid, nullptr,
               "phys=" + std::to_string(phys->index()) +
                   ";val=" + std::to_string(val));
}

void
CHAOSROBFault::observeFetchConsume(ThreadID tid, const PCStateBase &pc,
                                   InstSeqNum done_seq)
{
    if (mode != Mode::M004) return;
    if (!injected) return;
    // Full PCState Fetch actually consumes (pc + npc + mode/EL).
    const auto *arm = dynamic_cast<const ArmISA::PCState *>(&pc);
    const Addr npc = arm ? arm->npc() : 0;
    traceEvent(inject_event_id, "fetch_consume_m004", tid, nullptr,
               "consumed_pc=" + std::to_string(pc.instAddr()) +
                   ";consumed_npc=" + std::to_string(npc) +
                   ";done_seq=" + std::to_string(done_seq));
}

void
CHAOSROBFault::observeSquashCutoff(const char *consumer, ThreadID tid,
                                   InstSeqNum cutoff)
{
    if (mode != Mode::M005) return;
    if (!injected) return;
    traceEvent(inject_event_id,
               std::string("squash_cutoff_m005_") + consumer,
               tid, nullptr, "cutoff=" + std::to_string(cutoff));
}

void
CHAOSROBFault::observeM005Squash(const char *queue, ThreadID tid,
                                 InstSeqNum cutoff, const char *phase,
                                 const o3::DynInst *inst)
{
    if (mode != Mode::M005) return;
    if (!injected) return;

    const std::string q(queue);
    unsigned &cnt = (q == "iq") ? m005_iq_squashed : m005_lsq_squashed;

    if (std::string(phase) == "begin") {
        cnt = 0;
        traceEvent(inject_event_id, "m005_" + q + "_squash_begin", tid,
                   nullptr, "cutoff=" + std::to_string(cutoff) +
                       ";branch_seq=" + std::to_string(cutoff - 1));
    } else if (std::string(phase) == "inst") {
        ++cnt;
        traceEvent(inject_event_id, "m005_" + q + "_squash_inst", tid, inst,
                   "cutoff=" + std::to_string(cutoff) +
                       ";squashed_seq=" + std::to_string(inst->seqNum) +
                       ";squashed_pc=" +
                       std::to_string(inst->pcState().instAddr()));
    } else if (std::string(phase) == "end") {
        traceEvent(inject_event_id, "m005_" + q + "_squash_end", tid, nullptr,
                   "cutoff=" + std::to_string(cutoff) +
                       ";squashed_n=" + std::to_string(cnt) +
                       (cnt == 0 ? ";state=empty_no_match" : ""));
        cnt = 0;
    }
}

void
CHAOSROBFault::observeM005Writeback(ThreadID tid, const o3::DynInst *inst,
                                    int dependents)
{
    if (mode != Mode::M005 || !inst) return;
    // Producer = the instruction whose destination architectural register is
    // X21 (the child's source). Records BOTH the warmup `mov x21,#I` and the
    // test `mov x21,#M` — the audit distinguishes by dest value + phys reg.
    auto *isa = o3cpu->tcBase(tid)->getIsaPtr();
    const RegId x21 = ArmISA::int_reg::X21.flatten(*isa);
    for (int i = 0; i < inst->numDestRegs(); i++) {
        const RegId flat = inst->flattenedDestIdx(i);
        if (flat.classValue() != IntRegClass ||
            flat.index() != x21.index())
            continue;
        PhysRegIdPtr p = inst->renamedDestIdx(i);
        const uint64_t val = o3cpu->physRegFile().getReg(p);
        // WB == global-ready publish (IEW calls scoreboard->setReg on this
        // dest immediately after execute). Record dest phys + value + the
        // number of woken IQ dependents as the "ready publish" evidence.
        traceEvent(inject_event_id, "m005_producer_wb", tid, inst,
                   "dest_flat=" + std::to_string(flat.index()) +
                       ";dest_phys=" + std::to_string(p->index()) +
                       ";dest_val=" + std::to_string(val) +
                       ";global_ready=1" +
                       ";dependents=" + std::to_string(dependents));
        return;
    }
}

void
CHAOSROBFault::observeM005Rename(ThreadID tid, const o3::DynInst *inst,
                                 const RegId &flat_reg, PhysRegIdPtr phys_reg,
                                 bool ready)
{
    if (mode != Mode::M005 || !inst) return;
    // Consumer = the child `mov x20,x21` — source architectural register X21.
    auto *isa = o3cpu->tcBase(tid)->getIsaPtr();
    const RegId x21 = ArmISA::int_reg::X21.flatten(*isa);
    if (flat_reg.classValue() != IntRegClass ||
        flat_reg.index() != x21.index())
        return;
    traceEvent(inject_event_id, "m005_consumer_rename", tid, inst,
               "src_flat=" + std::to_string(flat_reg.index()) +
                   ";src_phys=" + std::to_string(phys_reg->index()) +
                   ";global_ready_at_rename=" + (ready ? "1" : "0"));
}

void
CHAOSROBFault::observeM002Rename(ThreadID tid, const o3::DynInst *inst,
                                 const RegId &flat_dest, PhysRegIdPtr new_phys,
                                 PhysRegIdPtr prev_phys)
{
    if (mode != Mode::M002 || !inst) return;
    if (flat_dest.classValue() != IntRegClass) return;
    traceEvent(0, "m002_rename_dest", tid, inst,
               "dest_flat=" + std::to_string(flat_dest.index()) +
                   ";new_phys=" + std::to_string(new_phys->index()) +
                   ";prev_phys=" + std::to_string(prev_phys->index()));
}

void
CHAOSROBFault::observeM002CommitPublish(ThreadID tid, const o3::DynInst *inst,
                                        const RegId &flat_dest,
                                        PhysRegIdPtr published_phys,
                                        PhysRegIdPtr freed_phys)
{
    if (mode != Mode::M002 || !inst) return;
    if (flat_dest.classValue() != IntRegClass) return;
    traceEvent(inject_event_id, "m002_commit_publish", tid, inst,
               "dest_flat=" + std::to_string(flat_dest.index()) +
                   ";published_phys=" + std::to_string(published_phys->index()) +
                   ";freed_phys=" + std::to_string(freed_phys->index()));
}

// ---- summary ------------------------------------------------------------

void
CHAOSROBFault::finalSummary()
{
    std::cout << "CHAOS_CLIP_ELIGIBLE_COUNT=" << eligible_seen << std::endl;
    std::cout << "CHAOS_CLIP_INJECTED=" << (injected ? 1 : 0) << std::endl;
    if (write_log && log_stream && log_stream->stream()) {
        std::ostringstream oss;
        oss << nextEventId() << ",0," << modeToString()
            << ",terminal,-1,-1," << curTick() << ",0,,"
            << "eligible_count=" << eligible_seen
            << ";injected=" << (injected ? 1 : 0)
            << ";fault_id=" << inject_event_id << "\n";
        *(log_stream->stream()) << oss.str();
        log_stream->stream()->flush();
    }
}

} // namespace gem5
