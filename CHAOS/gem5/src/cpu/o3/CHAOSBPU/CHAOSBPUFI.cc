#include "cpu/o3/CHAOSBPU/CHAOSBPUFI.hh"

#include <cstdio>

#include "sim/cur_tick.hh"
#include "base/trace.hh"
#include "debug/CHAOSBPU.hh"

namespace gem5
{

namespace
{
    static std::string q(Addr v)
    {
        char b[32];
        snprintf(b, sizeof(b), "0x%llx", (unsigned long long)v);
        return std::string(b);
    }
}

CHAOSBPUFI::CHAOSBPUFI(const CHAOSBPUFIParams &p)
    : SimObject(p),
      cpu(p.cpu),
      mutationEnabled(p.mutationEnabled),
      model(p.model),
      sampleRunID(p.sampleRunID),
      contextID(p.contextID),
      timingID(p.timingID),
      predictor(p.predictor),
      targetOrdinal_(p.targetOrdinal),
      targetBranchPC(p.targetBranchPC),
      retBranchPC(p.retBranchPC),
      goodTarget(p.goodTarget),
      altTarget(p.altTarget),
      actualDirTaken(p.actualDirTaken),
      traceFile(p.traceFile),
      outerBranchPC(p.outerBranchPC),
      watchAddrs(p.watchAddrs),
      eligibleSeen_(0),
      injected_(false),
      outerBranchId_(0),
      rasCounter_(0),
      rasHistoryCounter_(0),
      armDrop_(false),
      armDropPC_(0),
      commitSeq_(0),
      commitPc_(0),
      commitTaken_(false),
      lookupSeq_(0),
      lookupPc_(0),
      probeSeq_(0)
{
    branch_prediction::chaosBpuFi() = this;
    if (!traceFile.empty()) {
        traceStream_.open(traceFile, std::ios::out | std::ios::trunc);
    }
}

CHAOSBPUFI::~CHAOSBPUFI()
{
    if (traceStream_.is_open())
        traceStream_.close();
    if (branch_prediction::chaosBpuFi() == this)
        branch_prediction::chaosBpuFi() = nullptr;
}

bool
CHAOSBPUFI::eligibleForPC(Addr pc) const
{
    return model != "NONE" && pc == targetBranchPC;
}

bool
CHAOSBPUFI::relevantPC(Addr pc) const
{
    if (model == "NONE")
        return false;
    if (pc == targetBranchPC)
        return true;
    // M004: the fault is injected at the BL push, but the consumption
    // (predict/resolve/commit) happens at the paired RET.
    if (model == "M004" && retBranchPC != 0 && pc == retBranchPC)
        return true;
    // C05: the outer conditional branch (speculation boundary) is also
    // observation-relevant so its predict/resolve/commit are recorded.
    if (outerBranchPC != 0 && pc == outerBranchPC)
        return true;
    // C05: every watch-list address is observation-relevant, so predict /
    // resolve / commit are recorded for ALL outer branches (not just one).
    for (Addr w : watchAddrs)
        if (w != 0 && pc == w)
            return true;
    return false;
}

bool
CHAOSBPUFI::advanceEligible(InstSeqNum seqNum, Addr pc, const char *kind,
                            const char *detail)
{
    if (!eligibleForPC(pc))
        return false;
    ++eligibleSeen_;
    const bool apply =
        mutationEnabled && !injected_ && targetOrdinal_ != 0 &&
        eligibleSeen_ == targetOrdinal_;
    if (apply)
        injected_ = true;

    std::string extra = std::string("\"kind\":\"") + kind +
        "\",\"ordinal\":" + std::to_string(eligibleSeen_) +
        ",\"target_ordinal\":" + std::to_string(targetOrdinal_) +
        ",\"outer_branch_id\":" + std::to_string(outerBranchId_) +
        ",\"applied\":" + (apply ? "true" : "false");
    if (detail && *detail)
        extra += std::string(",") + detail;
    extra += "}";
    trace("eligible", seqNum, pc, extra);
    if (apply) {
        DPRINTF(CHAOSBPU,
                "BPU-FI apply model=%s kind=%s ordinal=%llu pc=%#x tick=%llu\n",
                model.c_str(), kind, (unsigned long long)eligibleSeen_,
                (unsigned int)pc, (unsigned long long)curTick());
    }
    return apply;
}

void
CHAOSBPUFI::trace(const char *type, InstSeqNum seqNum, Addr pc,
                  const std::string &extra)
{
    if (!traceStream_.is_open())
        return;
    traceStream_ << "{\"type\":\"" << type << "\""
                 << ",\"sample_run_id\":\"" << sampleRunID << "\""
                 << ",\"model\":\"" << model << "\""
                 << ",\"context\":\"" << contextID << "\""
                 << ",\"timing\":\"" << timingID << "\""
                 << ",\"predictor\":\"" << predictor << "\""
                 << ",\"seq\":" << seqNum
                 << ",\"pc\":\"" << q(pc) << "\""
                 << ",\"tick\":" << curTick()
                 << ",\"mutation_enabled\":" << (mutationEnabled ? "true" : "false")
                 << ",\"eligible_seen\":" << eligibleSeen_
                 << "," << extra << "\n";
    traceStream_.flush();
}

bool
CHAOSBPUFI::maskBTBHit(ThreadID tid, InstSeqNum seqNum, Addr pc,
                       bool predTaken, branch_prediction::BranchType brType)
{
    if (model != "M001")
        return false;
    // Only non-return unconditional direct branches use the BTB here
    // (caller already confirmed a raw BTB hit).
    const bool eligible = predTaken && (goodTarget != (pc + 4));
    if (!eligible)
        return false;
    bool apply = advanceEligible(seqNum, pc, "BTB_HIT",
        ("\"raw_btb_hit\":true,\"provider\":\"BTB\",\"entry_target\":\""
         + q(goodTarget) + "\",\"good\":\"" + q(goodTarget) + "\"").c_str());
    if (apply) {
        trace("predict_firstdiff", seqNum, pc,
              "\"raw_btb_hit\":true,\"effective_btb_hit\":false,"
              "\"fallthrough\":true}");
    }
    return apply;
}

bool
CHAOSBPUFI::invertCondDir(ThreadID tid, InstSeqNum seqNum, Addr pc,
                          bool rawDir, branch_prediction::BranchType brType)
{
    if (model != "M002")
        return rawDir;
    if (!eligibleForPC(pc))
        return rawDir;
    if (rawDir != actualDirTaken)
        return rawDir;  // raw direction must match actual for eligibility
    bool apply = advanceEligible(seqNum, pc, "COND_LOOKUP",
        ("\"raw_dir\":" + std::string(rawDir ? "true" : "false") +
         ",\"actual_dir\":" + std::string(actualDirTaken ? "true" : "false"))
        .c_str());
    if (apply) {
        bool eff = !rawDir;
        trace("predict_firstdiff", seqNum, pc,
              ("\"raw_dir\":" + std::string(rawDir ? "true" : "false") +
               ",\"effective_dir\":" + std::string(eff ? "true" : "false") +
               ",\"inverted\":true}").c_str());
        return eff;
    }
    return rawDir;
}

void
CHAOSBPUFI::substIndirectTarget(ThreadID tid, InstSeqNum seqNum, Addr pc,
                                PCStateBase &target)
{
    if (model != "M003")
        return;
    if (!eligibleForPC(pc))
        return;
    const Addr raw = target.instAddr();
    if (raw != goodTarget)
        return;  // only substitute when raw target == GOOD
    bool apply = advanceEligible(seqNum, pc, "INDIRECT_HIT",
        ("\"raw_target\":\"" + q(raw) + "\",\"good\":\"" + q(goodTarget)
         + "\",\"alt\":\"" + q(altTarget) + "\"").c_str());
    if (apply) {
        target.set(altTarget);
        trace("predict_firstdiff", seqNum, pc,
              ("\"raw_target\":\"" + q(raw) + "\",\"effective_target\":\""
               + q(altTarget) + "\",\"xn_actual\":\"" + q(goodTarget) + "\"}")
              .c_str());
    }
}

void
CHAOSBPUFI::substRasPush(ThreadID tid, InstSeqNum seqNum, Addr pc,
                         PCStateBase &returnAddr)
{
    if (model != "M004")
        return;
    if (!eligibleForPC(pc))
        return;
    const Addr raw = returnAddr.instAddr();
    if (raw != goodTarget)
        return;  // only substitute the frozen return address
    bool apply = advanceEligible(seqNum, pc, "RAS_PUSH",
        ("\"stored_return\":\"" + q(raw) + "\",\"good\":\"" + q(goodTarget)
         + "\",\"alt\":\"" + q(altTarget) + "\"").c_str());
    if (apply) {
        returnAddr.set(altTarget);
        trace("predict_firstdiff", seqNum, pc,
              ("\"stored_return\":\"" + q(raw) + "\",\"effective_stored\":\""
               + q(altTarget) + "\"}").c_str());
    }
}

void
CHAOSBPUFI::observeRasPush(ThreadID tid, InstSeqNum seqNum, Addr callPc,
                           Addr stored, unsigned slot, unsigned depth,
                           void *rasHistory)
{
    if (model != "M004")
        return;
    bool isTarget = (callPc == targetBranchPC);
    uint64_t push_id = ++rasCounter_;
    uint64_t history_id = ++rasHistoryCounter_;

    // Record the operation keyed by the native RASHistory pointer so a later
    // squash can undo exactly this push (LIFO order => top of stack).
    RasOpRecord rec;
    rec.history_id = history_id;
    rec.isPop = false;
    rec.push_id = push_id;
    rasOps_[rasHistory] = rec;

    rasStack_.push_back(RasSidecarEntry{push_id, stored, isTarget});

    if (isTarget) {
        trace("ras_push", seqNum, callPc,
              ("\"history_id\":" + std::to_string(history_id) +
               ",\"push_id\":" + std::to_string(push_id) +
               ",\"stored_return\":\"" + q(stored) + "\"" +
               ",\"slot\":" + std::to_string(slot) +
               ",\"depth\":" + std::to_string(depth) + "}").c_str());
    }
    if (depth != rasStack_.size()) {
        trace("ras_sidecar_divergence", seqNum, callPc,
              ("\"op\":\"push\",\"sidecar_depth\":" + std::to_string(rasStack_.size()) +
               ",\"native_depth\":" + std::to_string(depth) + "}").c_str());
    }
}

void
CHAOSBPUFI::observeRasPop(ThreadID tid, InstSeqNum seqNum, Addr retPc,
                          Addr popped, unsigned slot, unsigned depth,
                          void *rasHistory, const char *kind)
{
    if (model != "M004")
        return;
    uint64_t paired = 0;
    bool isTarget = false;
    RasSidecarEntry poppedEntry{0, 0, false};
    if (!rasStack_.empty()) {
        poppedEntry = rasStack_.back();
        paired = poppedEntry.push_id;
        isTarget = poppedEntry.isTarget;
    }
    uint64_t history_id = ++rasHistoryCounter_;

    RasOpRecord rec;
    rec.history_id = history_id;
    rec.isPop = true;
    rec.push_id = paired;
    rec.poppedEntry = poppedEntry;
    rasOps_[rasHistory] = rec;

    if (!rasStack_.empty())
        rasStack_.pop_back();

    if (isTarget) {
        trace("ras_pop", seqNum, retPc,
              ("\"history_id\":" + std::to_string(history_id) +
               ",\"paired_push_id\":" + std::to_string(paired) +
               ",\"popped_target\":\"" + q(popped) + "\"" +
               ",\"slot\":" + std::to_string(slot) +
               ",\"depth\":" + std::to_string(depth) +
               ",\"pop_kind\":\"" + std::string(kind) + "\"}").c_str());
    }
    if (depth != rasStack_.size()) {
        trace("ras_sidecar_divergence", seqNum, retPc,
              ("\"op\":\"pop\",\"sidecar_depth\":" + std::to_string(rasStack_.size()) +
               ",\"native_depth\":" + std::to_string(depth) + "}").c_str());
    }
}

void
CHAOSBPUFI::observeRasRollback(ThreadID tid, InstSeqNum seqNum, Addr pc,
                               void *rasHistory)
{
    if (model != "M004")
        return;
    // Find the operation recorded for this native RASHistory and undo it,
    // mirroring ReturnAddrStack::squash (push -> pop, pop -> restore).
    auto it = rasOps_.find(rasHistory);
    if (it == rasOps_.end()) {
        // No recorded op (e.g. C03 target BL push already consumed by the
        // paired RET commit and cleaned up). Nothing to restore.
        return;
    }
    RasOpRecord rec = it->second;
    rasOps_.erase(it);

    if (rec.isPop) {
        // A speculative RET pop is being squashed: restore the popped entry.
        rasStack_.push_back(rec.poppedEntry);
        if (rec.poppedEntry.isTarget) {
            trace("ras_restore", seqNum, pc,
                  ("\"history_id\":" + std::to_string(rec.history_id) +
                   ",\"operation\":\"pop\"" +
                   ",\"restored_push_id\":" + std::to_string(rec.poppedEntry.push_id) +
                   ",\"reason\":\"speculative_ret_pop_squashed\"" +
                   ",\"sidecar_depth\":" + std::to_string(rasStack_.size()) + "}")
                  .c_str());
        }
    } else {
        // A pushed call is being squashed: undo the push (top of stack, LIFO).
        if (!rasStack_.empty() && rasStack_.back().push_id == rec.push_id) {
            RasSidecarEntry e = rasStack_.back();
            rasStack_.pop_back();
            if (e.isTarget) {
                trace("ras_restore", seqNum, pc,
                      ("\"history_id\":" + std::to_string(rec.history_id) +
                       ",\"operation\":\"push\"" +
                       ",\"restored_push_id\":" + std::to_string(rec.push_id) +
                       ",\"reason\":\"call_push_squashed\"" +
                       ",\"sidecar_depth\":" + std::to_string(rasStack_.size()) + "}")
                      .c_str());
            }
        }
    }
}

void
CHAOSBPUFI::observeRasCommit(ThreadID tid, InstSeqNum seqNum, Addr pc,
                             void *rasHistory)
{
    if (model != "M004")
        return;
    auto it = rasOps_.find(rasHistory);
    if (it == rasOps_.end())
        return;
    RasOpRecord rec = it->second;
    rasOps_.erase(it);

    if (rec.isPop) {
        // A committed RET pop: the popped entry is now the final consumer.
        trace("ras_commit", seqNum, pc,
              ("\"history_id\":" + std::to_string(rec.history_id) +
               ",\"operation\":\"pop\"" +
               ",\"push_id\":" + std::to_string(rec.push_id) +
               ",\"committed\":true}").c_str());
    } else {
        trace("ras_commit", seqNum, pc,
              ("\"history_id\":" + std::to_string(rec.history_id) +
               ",\"operation\":\"push\"" +
               ",\"push_id\":" + std::to_string(rec.push_id) +
               ",\"committed\":true}").c_str());
    }
}

void
CHAOSBPUFI::observeLookupContext(ThreadID tid, InstSeqNum seqNum, Addr pc)
{
    if (model != "M005")
        return;
    lookupSeq_ = seqNum;
    lookupPc_ = pc;
}

void
CHAOSBPUFI::observeCommitUpdate(ThreadID tid, InstSeqNum seqNum, Addr pc,
                                bool taken)
{
    if (model != "M005")
        return;
    // Always record the commit context (real seqNum/pc/taken) for the
    // same-index audit; the drop is armed only for the target PC.
    commitSeq_ = seqNum;
    commitPc_ = pc;
    commitTaken_ = taken;
    if (eligibleForPC(pc)) {
        armDropPC_ = pc;
        armDrop_ = true;
    }
}

void
CHAOSBPUFI::observeLocalUpdateAudit(ThreadID tid, Addr pc, unsigned idx,
                                    int oldCounter, bool taken)
{
    if (model != "M005")
        return;
    // Record every non-squashed commit update (all PCs) with its index, so
    // the driver can prove no other same-index write occurs between U and P.
    bool isTarget = (pc == targetBranchPC);
    trace("local_update_audit", commitSeq_, pc,
          ("\"counter_idx\":" + std::to_string(idx) +
           ",\"old_counter\":" + std::to_string(oldCounter) +
           ",\"taken\":" + std::string(taken ? "true" : "false") +
           ",\"is_target\":" + std::string(isTarget ? "true" : "false") + "}")
          .c_str());
}

bool
CHAOSBPUFI::dropLocalUpdate(ThreadID tid, Addr pc, unsigned idx,
                            int oldCounter, bool taken)
{
    if (model != "M005")
        return false;
    if (!eligibleForPC(pc))
        return false;
    const bool thresholdCross =
        (oldCounter == 1 && taken) || (oldCounter == 2 && !taken);
    // Effective gating: the drop is only valid when the commit context is
    // armed and matches this PC (the commit->update transition is synchronous).
    const bool armed = armDrop_ && armDropPC_ == pc && commitPc_ == pc;
    armDrop_ = false;
    armDropPC_ = 0;
    if (!armed || !thresholdCross)
        return false;

    bool apply = advanceEligible(commitSeq_, pc, "LOCALBP_UPDATE",
        ("\"counter_idx\":" + std::to_string(idx) +
         ",\"old_counter\":" + std::to_string(oldCounter) +
         ",\"taken\":" + std::string(taken ? "true" : "false") +
         ",\"squashed\":false,\"armed\":true").c_str());

    if (apply) {
        const int expected = taken ? oldCounter + 1 : oldCounter - 1;
        trace("update_suppressed", commitSeq_, pc,
              ("\"counter_idx\":" + std::to_string(idx) +
               ",\"old_counter\":" + std::to_string(oldCounter) +
               ",\"expected_counter\":" + std::to_string(expected) +
               ",\"actual_counter\":" + std::to_string(oldCounter) +
               ",\"drop\":true}").c_str());
        return true;
    }
    return false;
}

void
CHAOSBPUFI::observeLocalLookup(ThreadID tid, Addr pc, unsigned idx,
                               int counter, bool pred)
{
    if (model != "M005")
        return;
    if (!eligibleForPC(pc))
        return;
    ++probeSeq_;
    // Use the real DynInstSeqNum captured at the BPredUnit::predict lookup
    // context; probe_id is a distinct trace-only ordinal (not a seqNum).
    trace("probe_lookup", lookupSeq_, pc,
          ("\"counter_idx\":" + std::to_string(idx) +
           ",\"counter\":" + std::to_string(counter) +
           ",\"probe_dir\":" + std::string(pred ? "true" : "false") +
           ",\"probe_id\":" + std::to_string(probeSeq_) + "}").c_str());
}

void
CHAOSBPUFI::observeSquash(ThreadID tid, InstSeqNum seqNum, Addr pc,
                          Addr corrTarget, bool actuallyTaken, bool fromCommit,
                          bool predTaken, Addr predTarget)
{
    if (!relevantPC(pc))
        return;
    // C05 correlation: an outer-branch mispredict gets a fresh id that the
    // immediately following target eligible event carries as its parent.
    const bool isTarget = (pc == targetBranchPC) ||
                          (model == "M004" && retBranchPC != 0 && pc == retBranchPC);
    const bool isOuter = !isTarget;
    if (isOuter)
        ++outerBranchId_;
    trace("resolve_squash", seqNum, pc,
          ("\"pred_taken\":" + std::string(predTaken ? "true" : "false") +
           ",\"pred_target\":\"" + q(predTarget) + "\"" +
           ",\"actual_taken\":" + std::string(actuallyTaken ? "true" : "false") +
           ",\"actual_pc\":\"" + q(corrTarget) + "\"" +
           ",\"recovery_origin\":" + std::string(fromCommit ? "\"commit\"" : "\"decode\"") +
           ",\"role\":\"" + std::string(isOuter ? "outer" : "target") + "\"" +
           ",\"outer_branch_id\":" + std::to_string(outerBranchId_) +
           "}").c_str());
    // NOTE (round 3): fetch_consumed is no longer hardcoded; the driver derives
    // it from real fetch_inst_create / fetch_request events (see observeFetch*).
}

void
CHAOSBPUFI::observeCommit(ThreadID tid, InstSeqNum seqNum, Addr pc,
                          bool mispredict, bool actuallyTaken, Addr target)
{
    if (!relevantPC(pc))
        return;
    const bool isTarget = (pc == targetBranchPC) ||
                          (model == "M004" && retBranchPC != 0 && pc == retBranchPC);
    const bool isOuter = !isTarget;
    trace("commit_retire", seqNum, pc,
          ("\"mispredict\":" + std::string(mispredict ? "true" : "false") +
           ",\"actually_taken\":" + std::string(actuallyTaken ? "true" : "false") +
           ",\"retired_pc\":\"" + q(pc) + "\"" +
           ",\"target\":\"" + q(target) + "\"" +
           ",\"role\":\"" + std::string(isOuter ? "outer" : "target") + "\"}").c_str());
}

void
CHAOSBPUFI::observePredict(ThreadID tid, InstSeqNum seqNum, Addr pc,
                           bool predTaken, Addr predTarget, const char *provider)
{
    if (!relevantPC(pc))
        return;
    const bool isTarget = (pc == targetBranchPC) ||
                          (model == "M004" && retBranchPC != 0 && pc == retBranchPC);
    const bool isOuter = !isTarget;
    trace("predict", seqNum, pc,
          ("\"pred_taken\":" + std::string(predTaken ? "true" : "false") +
           ",\"pred_target\":\"" + q(predTarget) + "\"" +
           ",\"provider\":\"" + std::string(provider) + "\"" +
           ",\"role\":\"" + std::string(isOuter ? "outer" : "target") + "\"}").c_str());
}

bool
CHAOSBPUFI::isInterestingAddr(Addr a) const
{
    const Addr W = 256;  // wrong-path window (covers C04 chains up to ~64 instr)
    auto near = [&](Addr base) {
        return base != 0 && a >= base - W && a <= base + W;
    };
    // Explicit trace watch-list (outer taken/decoy, outer fall-through,
    // wrong-path and correct-path key instruction PCs) — exact match.
    for (Addr w : watchAddrs) {
        if (w != 0 && a == w)
            return true;
    }
    if (near(targetBranchPC))
        return true;
    if (near(goodTarget))
        return true;
    if (near(altTarget))
        return true;
    if (near(retBranchPC))
        return true;
    if (near(outerBranchPC))
        return true;
    return false;
}

void
CHAOSBPUFI::observeFetchRequest(ThreadID tid, Addr blockPC, Addr instPC)
{
    if (model == "NONE")
        return;
    if (!isInterestingAddr(instPC) && !isInterestingAddr(blockPC))
        return;
    trace("fetch_request", 0, instPC,
          ("\"block_pc\":\"" + q(blockPC) + "\"}").c_str());
}

void
CHAOSBPUFI::observeFetchInst(ThreadID tid, InstSeqNum seq, Addr instPC, Addr nextPC)
{
    if (model == "NONE")
        return;
    if (!isInterestingAddr(instPC))
        return;
    trace("fetch_inst_create", seq, instPC,
          ("\"next_pc\":\"" + q(nextPC) + "\"}").c_str());
}

void
CHAOSBPUFI::observeFetchSquash(ThreadID tid, Addr newPC, Addr squashPC)
{
    if (model == "NONE")
        return;
    if (!isInterestingAddr(newPC) && !isInterestingAddr(squashPC))
        return;
    trace("fetch_squash", 0, squashPC,
          ("\"redirect_pc\":\"" + q(newPC) + "\"}").c_str());
}

} // namespace gem5
