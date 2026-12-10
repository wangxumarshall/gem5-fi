/*
 * CHAOSBPUFI — BPU 5×3 directed single-shot fault injector (BPU-M001..M005).
 *
 * This is the BPU-unit formal-experiment injector for the 5-model / 5-context
 * / 3-timing frozen design (Excel sheets 17-25). It is NOT the legacy
 * CHAOSBPU probability/window injector (dir_flip/target_flip/ras_flip), which
 * is kept as-is and disabled for this campaign.
 *
 * Semantics:
 *   - One global instance per run (chaosBpuFi()), self-registered in the ctor.
 *   - The driver pre-scans each (Model,Context) fault-off to obtain N eligible
 *     events, then runs the fault with a concrete targetOrdinal (T01/T02/T03
 *     = ceil(0.1/0.5/0.9 * N)). countOnly (mutationEnabled=false) never
 *     mutates and only counts + traces eligibility.
 *   - Each model has one frozen hook site; the injector only changes the
 *     targeted output copy and never re-writes table entries, Xn, NZCV, or
 *     RAS structure.
 */

#ifndef __CPU_O3_CHAOSBPU_CHAOSBPUFI_HH__
#define __CPU_O3_CHAOSBPU_CHAOSBPUFI_HH__

#include <fstream>
#include <string>
#include <unordered_map>
#include <utility>
#include <vector>

#include "params/CHAOSBPUFI.hh"
#include "sim/sim_object.hh"
#include "base/types.hh"
#include "cpu/inst_seq.hh"
#include "cpu/pred/branch_type.hh"
#include "arch/generic/pcstate.hh"

namespace gem5
{

class CHAOSBPUFI : public SimObject
{
  public:
    CHAOSBPUFI(const CHAOSBPUFIParams &p);
    ~CHAOSBPUFI();

    // ---- model-specific injection hooks (called from the frozen sites) ----

    /** M001 BTB_HIT_MASK_ONCE: called after SimpleBTB::lookup returns a real
     *  target and before the effective provider=BTB assignment is consumed.
     *  Returns true to MASK (suppress) the effective BTB hit this once. */
    bool maskBTBHit(ThreadID tid, InstSeqNum seqNum, Addr pc,
                    bool predTaken, branch_prediction::BranchType brType);

    /** M002 COND_LOOKUP_BOOL_INVERT: called after cPred->lookup returns the
     *  raw direction and before direction dispatch/history update. Returns the
     *  effective direction (raw, or inverted once). */
    bool invertCondDir(ThreadID tid, InstSeqNum seqNum, Addr pc,
                       bool rawDir, branch_prediction::BranchType brType);

    /** M003 INDIRECT_TARGET_SUBSTITUTE: called after SimpleIndirectPredictor
     *  true hit copies way->target into the output PCState. Mutates only the
     *  output copy (target), never way->target / Xn. */
    void substIndirectTarget(ThreadID tid, InstSeqNum seqNum, Addr pc,
                             PCStateBase &target);

    /** M004 RAS_PUSH_STORED_PC_SUBSTITUTE: called after buildRetPC produces
     *  the normal return address and before ras->push consumes it. Mutates
     *  only the pushed PCState copy. */
    void substRasPush(ThreadID tid, InstSeqNum seqNum, Addr pc,
                      PCStateBase &returnAddr);

    /** M004: called after ras->push (native RAS state available). Records the
     *  BL push event keyed by the native RASHistory pointer (rasHistory), so a
     *  later squash can restore the exact sidecar snapshot. */
    void observeRasPush(ThreadID tid, InstSeqNum seqNum, Addr callPc,
                        Addr stored, unsigned slot, unsigned depth,
                        void *rasHistory);

    /** M004: called after ras->pop on the return path. Records the RET pop
     *  event with the popped value, the paired push id, and the native
     *  RASHistory pointer (so a squash can restore the popped entry). */
    void observeRasPop(ThreadID tid, InstSeqNum seqNum, Addr retPc,
                       Addr popped, unsigned slot, unsigned depth,
                       void *rasHistory, const char *kind);

    /** M004: called from BPredUnit::squashHistory (before ras->squash) and the
     *  squash-correction path. Restores the sidecar snapshot recorded for the
     *  native RASHistory (speculative pop -> restored push; pushed -> undone
     *  push). */
    void observeRasRollback(ThreadID tid, InstSeqNum seqNum, Addr pc,
                            void *rasHistory);

    /** M004: called from BPredUnit::commitBranch (before ras->commit). Cleans
     *  up the sidecar snapshot for a committed native RASHistory (does NOT
     *  change native RAS state). */
    void observeRasCommit(ThreadID tid, InstSeqNum seqNum, Addr pc,
                          void *rasHistory);

    /** M005: real DynInstSeqNum context for a conditional-direction lookup.
     *  Called from BPredUnit::predict right before cPred->lookup, so the
     *  LocalBP probe lookup can be associated with the real seqNum. */
    void observeLookupContext(ThreadID tid, InstSeqNum seqNum, Addr pc);

    /** M005 LOCALBP_DROP_THRESHOLD_UPDATE: commit-side observation. Called
     *  from BPredUnit::commitBranch (has seqNum) before the non-squash
     *  cPred->update, to arm the drop for the matching LocalBP::update and
     *  to record the commit context for the same-index audit. */
    void observeCommitUpdate(ThreadID tid, InstSeqNum seqNum, Addr pc,
                             bool taken);

    /** M005 (write site): called inside LocalBP::update after index
     *  resolution, before the counter write. Returns true to DROP the write. */
    bool dropLocalUpdate(ThreadID tid, Addr pc, unsigned idx,
                         int oldCounter, bool taken);

    /** M005 (probe site): called inside LocalBP::lookup to record the P probe
     *  (same static PC) reading the counter after the U update. Uses the real
     *  seqNum from observeLookupContext. */
    void observeLocalLookup(ThreadID tid, Addr pc, unsigned idx,
                            int counter, bool pred);

    /** M005: called inside LocalBP::update for EVERY non-squashed commit
     *  update (all PCs). Records (pc, index, old counter, taken, commit seq)
     *  so the driver can prove no other same-index write occurs between U and
     *  P. */
    void observeLocalUpdateAudit(ThreadID tid, Addr pc, unsigned idx,
                                 int oldCounter, bool taken);

    // ---- recovery / retirement observation (all models, target PC only) ----

    /** Called from BPredUnit::squash(sn, corr_target, actually_taken,
     *  from_commit) when the mispredicted branch is the target PC. */
    void observeSquash(ThreadID tid, InstSeqNum seqNum, Addr pc,
                       Addr corrTarget, bool actuallyTaken, bool fromCommit,
                       bool predTaken, Addr predTarget);

    /** Called from BPredUnit::commitBranch when the committed branch is the
     *  target PC. */
    void observeCommit(ThreadID tid, InstSeqNum seqNum, Addr pc,
                       bool mispredict, bool actuallyTaken, Addr target);

    /** Called from the target PC's normal (non-squash) predict to record the
     *  raw/effective prediction of the target branch. */
    void observePredict(ThreadID tid, InstSeqNum seqNum, Addr pc,
                        bool predTaken, Addr predTarget, const char *provider);

    // ---- real Fetch observation (round 3: no hardcoded fetch_consumed) ----

    /** Called from O3 Fetch::fetchCacheLine when a fetch request is issued. */
    void observeFetchRequest(ThreadID tid, Addr blockPC, Addr instPC);

    /** Called from O3 Fetch::buildInst when a dynamic instruction is created.
     *  Records only instructions at "interesting" PCs (target/good/alt/ret and
     *  their wrong-path windows) so the driver can prove real fetch
     *  consumption of the wrong path. */
    void observeFetchInst(ThreadID tid, InstSeqNum seq, Addr instPC, Addr nextPC);

    /** Called from O3 Fetch::doSquash when the fetch stage redirects. */
    void observeFetchSquash(ThreadID tid, Addr newPC, Addr squashPC);

    // ---- accessors for the driver / config ----
    bool isEnabled() const { return mutationEnabled; }
    bool injected() const { return injected_; }
    uint64_t eligibleCount() const { return eligibleSeen_; }
    uint64_t targetOrdinal() const { return targetOrdinal_; }

  private:
    bool eligibleForPC(Addr pc) const;
    // Observation-relevant PCs (eligibility stays at the injection PC only):
    // for M004 the RET consumption happens at retBranchPC.
    bool relevantPC(Addr pc) const;
    // True if the address is within the wrong-path / interesting window of the
    // target branch, GOOD, ALT or (M004) RET PC. Used to bound fetch trace.
    bool isInterestingAddr(Addr a) const;

    // Advance the eligible-event counter and decide whether to apply.
    // Returns true when the mutation must be applied for this event.
    bool advanceEligible(InstSeqNum seqNum, Addr pc, const char *kind,
                         const char *detail = "");

    void trace(const char *type, InstSeqNum seqNum, Addr pc,
               const std::string &extra);

    BaseCPU *cpu;
    bool mutationEnabled;
    std::string model;        // "M001".."M005"
    std::string sampleRunID;
    std::string contextID;
    std::string timingID;
    std::string predictor;
    uint64_t targetOrdinal_;  // 1-based eligible ordinal to inject at; 0 = never
    Addr targetBranchPC;      // the frozen static target branch PC
    Addr retBranchPC;         // M004: paired RET PC for consumption observation
    Addr goodTarget;          // GOOD address (eligibility + trace)
    Addr altTarget;           // ALT address (M003/M004)
    bool actualDirTaken;      // M002: frozen actual direction of the target B.cond
    std::string traceFile;    // absolute path to JSONL trace
    Addr outerBranchPC;       // C05: outer conditional branch PC (observation only)
    std::vector<Addr> watchAddrs;  // explicit trace watch-list addresses

    uint64_t eligibleSeen_;
    bool injected_;
    uint64_t outerBranchId_;  // monotonic id of the most recent outer mispredict

    // M004 RAS sidecar (observation only, mirrors native RAS). Tracks the
    // native RAS stack contents (push_id / stored / isTarget) so a speculative
    // RET pop can be restored on squash, exactly like the native RASHistory.
    struct RasSidecarEntry {
        uint64_t push_id;
        Addr stored;
        bool isTarget;
    };
    struct RasOpRecord {
        uint64_t history_id;
        bool isPop;                   // true = pop, false = push
        uint64_t push_id;             // pushed id (push) / paired push id (pop)
        RasSidecarEntry poppedEntry;  // valid for pop (re-push on restore)
    };
    std::vector<RasSidecarEntry> rasStack_;      // top = back
    std::unordered_map<void*, RasOpRecord> rasOps_;  // native RASHistory* -> rec
    uint64_t rasCounter_;        // monotonic push_id
    uint64_t rasHistoryCounter_; // monotonic history_id

    // M005: commit context (real seqNum/pc/taken of the in-flight commit).
    bool armDrop_;            // armed when the target PC commit update is due
    Addr armDropPC_;
    InstSeqNum commitSeq_;
    Addr commitPc_;
    bool commitTaken_;

    // M005: direction-lookup context (real seqNum/pc of the in-flight lookup).
    InstSeqNum lookupSeq_;
    Addr lookupPc_;
    uint64_t probeSeq_;        // M005: monotonic probe ordinal (trace only)

    std::ofstream traceStream_;
};

// Global registry (one CHAOSBPUFI per run). Inline static local is shared
// across translation units.
namespace branch_prediction
{
    inline CHAOSBPUFI *&chaosBpuFi()
    {
        static CHAOSBPUFI *fi = nullptr;
        return fi;
    }
}

} // namespace gem5

#endif // __CPU_O3_CHAOSBPU_CHAOSBPUFI_HH__
