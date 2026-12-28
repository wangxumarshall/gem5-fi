#ifndef __CPU_O3_CHAOS_ROBFAULT_HH__
#define __CPU_O3_CHAOS_ROBFAULT_HH__

// CHAOSROBFault — ROB/Commit unit formal fault-injection experiment
// (ROB-M001..M005). ONE SimObject, five frozen fault models gated by `model`.
//
// Architecture: self-attaches at startup() to o3::CPU via a setter on
// Commit (commit.hh: chaosROBFault pointer), mirroring the CHAOSRAS /
// CHAOSCommitTrace setter-attach pattern. Each model has a thin hook in
// commit.cc returning through this module, which performs (a) eligibility
// gating + deterministic event selection, (b) the actual state mutation,
// and (c) a structured fault-event trace (one CSV line per event with
// EventID / ParentEventID for causal-link reconstruction downstream).
//
// N/A_DETERMINISTIC selection: countOnly consumes eligible events and emits
// CHAOS_CLIP_ELIGIBLE_COUNT=<n> on stdout at end of sim. The driver computes
// K = ceil(p*N) and reruns with eventsToSkip = K-1 so the single mutation
// lands on the K-th eligible event. Each (model,context) prescan must see
// N>=3 and three distinct K before formal injection.

#include <cstdint>
#include <string>

#include "arch/generic/pcstate.hh"  // PCStateBase (M004)
#include "base/types.hh"
#include "cpu/base.hh"
#include "cpu/inst_seq.hh"          // InstSeqNum (M005)
#include "cpu/o3/dyn_inst_ptr.hh"
#include "cpu/reg_class.hh"         // PhysRegIdPtr (M002)
#include "params/CHAOSROBFault.hh"
#include "sim/sim_object.hh"

namespace gem5
{
namespace o3 { class CPU; }
namespace o3 { class UnifiedRenameMap; }
class OutputStream;

class CHAOSROBFault : public SimObject
{
  public:
    CHAOSROBFault(const CHAOSROBFaultParams &p);
    ~CHAOSROBFault();

    void startup() override;  // self-attach to o3::CPU / Commit

    // ---- M001 (Commit::markCompletedInsts, setCanCommit site) ----
    // Returns true => the caller must SKIP the immediate setCanCommit: the
    // module has saved the DynInstPtr and scheduled a bounded clockEdge
    // (+delayCycles) release that re-validates and (if still live) calls
    // setCanCommit exactly once. Return false => zero regression.
    bool maybeDelayCanCommit(const o3::DynInstPtr &inst);

    // ---- M002 (Commit::commitHead, renameMap setEntry loop) ----
    // Returns the PhysRegIdPtr to publish for the idx-th destination. For
    // M002 on the target MOV X0,#A it returns Palt (X19's committed phys);
    // otherwise returns `orig` unchanged (zero regression). `map` is the
    // committed UnifiedRenameMap so the module can read X19's live mapping.
    PhysRegIdPtr maybeSubstituteCommitTag(ThreadID tid, o3::DynInst *head,
                                          int idx, PhysRegIdPtr orig,
                                          o3::UnifiedRenameMap *map);

    // ---- M003 (Commit::commitHead, pending Fault decision) ----
    // For the target SoftwareBreakpoint BRK this clears the pending Fault
    // (head->getFault() = NoFault) and returns true; otherwise false.
    bool maybeSuppressBrk(ThreadID tid, o3::DynInst *head);

    // ---- M004 (Commit::commit, branch-recovery PCState publish) ----
    // Replaces the outgoing commitInfo PCState with the ALT landing (full
    // PCState via set(Addr) which preserves mode/EL/AArch64 and rewrites npc).
    // Returns true if substituted. Called AFTER set(dst, fromIEW->pc);
    // `mispredict` is the branch that caused the recovery (for gating/log).
    bool maybeSubstituteRedirectPc(ThreadID tid,
                                   const o3::DynInstPtr &mispredict,
                                   PCStateBase *out_pc);

    // ---- M005 (Commit::commit, squash cutoff broadcast) ----
    // Returns the (possibly extended) cutoff. For M005 on a true mispredict
    // whose child (branch.seq+1) is live+executed+NoFault+canCommit, returns
    // child.seq; otherwise returns `normal_cutoff` unchanged.
    InstSeqNum maybeExtendCutoff(ThreadID tid, InstSeqNum normal_cutoff);

    // ---- end-of-sim summary (registered exit callback) ----
    void finalSummary();

    // ==== passive trace observers (round 2+3, read-only, no state change) ====
    // M001: called from Commit::commitInsts each cycle BEFORE commit
    // eligibility filtering / early exit; records head state during the
    // pending delay window (head reached / head stall ongoing). `head` is the
    // target thread's ROB head instruction, or nullptr if the ROB is empty.
    void observeCommitHead(ThreadID tid, const o3::DynInst *head);

    // M001: called from Commit::commitInsts after a head commits; records the
    // target ADD's own commit/retire (ends any head-stall window).
    void observeM001Commit(ThreadID tid, InstSeqNum seq);

    // M002: called from CPU::getArchReg; records the architectural read of X0
    // through the committed-map path (incl. the SVC exit ABI read).
    void observeArchRead(ThreadID tid, const RegId &flat_reg,
                         PhysRegIdPtr phys, RegVal val);

    // M004: called from Fetch::checkSignalsAndUpdate; records the PCState that
    // Fetch actually consumes from the Commit recovery (vs what Commit posted).
    void observeFetchConsume(ThreadID tid, const PCStateBase &pc,
                             InstSeqNum done_seq);

    // M005: called from ROB::doSquash / Rename::checkSignalsAndUpdate /
    // IEW::squash; records the per-module cutoff each recovery consumer uses.
    void observeSquashCutoff(const char *consumer, ThreadID tid,
                             InstSeqNum cutoff);

    // M005 (round 3): IQ/LSQ per-victim squash observation. `phase` is
    // "begin" (cutoff only), "inst" (one squashed victim), or "end" (count).
    // Read-only: never mutates the queue or the instruction.
    void observeM005Squash(const char *queue, ThreadID tid, InstSeqNum cutoff,
                           const char *phase, const o3::DynInst *inst);

    // M005 (round 4): producer-writeback (IEW) and consumer-rename (Rename)
    // observation — read-only. Records the X21 producer's WB (dest phys reg +
    // value + global-ready publish) and the child's source-phys-reg rename,
    // so the audit can prove WB-before-Rename and same-phys-reg correlation.
    void observeM005Writeback(ThreadID tid, const o3::DynInst *inst,
                              int dependents);
    void observeM005Rename(ThreadID tid, const o3::DynInst *inst,
                           const RegId &flat_reg, PhysRegIdPtr phys_reg,
                           bool ready);

    // M002 (round 5): phys-register lifecycle observation (read-only).
    // Records the dest allocation at Rename (new + prev phys regs) and the
    // committed-map publication at Commit (published + freed phys regs), so
    // the audit can trace Pnew/Palt allocation + release + reuse.
    void observeM002Rename(ThreadID tid, const o3::DynInst *inst,
                           const RegId &flat_dest, PhysRegIdPtr new_phys,
                           PhysRegIdPtr prev_phys);
    void observeM002CommitPublish(ThreadID tid, const o3::DynInst *inst,
                                  const RegId &flat_dest,
                                  PhysRegIdPtr published_phys,
                                  PhysRegIdPtr freed_phys);

  private:
    enum class Mode { M001, M002, M003, M004, M005 };
    static Mode stringToMode(const std::string &s);
    const char *modeToString() const;

    // Structured fault-event trace: one CSV line per event. Returns the
    // assigned EventID (so the caller can record it as the FaultID).
    uint64_t traceEvent(uint64_t parent, const std::string &type, ThreadID tid,
                        const o3::DynInst *inst, const std::string &detail);
    uint64_t nextEventId() { return ++event_id_seq; }

    // Eligibility gate shared by all models: exact targetPc match (if set)
    // plus optional targetOp substring ('' = any). Returns true if `inst`
    // qualifies as a *candidate* event (before ordinal selection).
    bool isTargetEvent(const o3::DynInst *inst, Addr pc) const;

    // Deterministic ordinal selection: returns true if this eligible event is
    // the one to inject into (eligible_seen reaches eventsToSkip). Bumps
    // eligible_seen for every eligible event (count-only path included).
    bool selectEvent(const o3::DynInst *inst, Addr pc);

    // M001 delayed-release: re-validate the pending inst and either
    // setCanCommit() (release) or record cancel_reason (cancel).
    void m001Release();
    static constexpr const char *m001CancelReason(const o3::DynInstPtr &inst);

    BaseCPU *cpu = nullptr;
    o3::CPU *o3cpu = nullptr;

    Mode mode;
    bool count_only;
    uint64_t events_to_skip;
    Addr target_pc;
    std::string target_op;
    uint32_t delay_cycles;
    Addr alt_pc;
    InstSeqNum child_seq;   // 0 = derive (branch.seq+1)
    Addr child_pc;          // 0 = no identity gate (M005 child PC check)
    bool write_log;

    // trace state
    OutputStream *log_stream = nullptr;
    uint64_t event_id_seq = 0;
    uint64_t eligible_seen = 0;       // eligible events consumed so far
    uint64_t inject_event_id = 0;     // EventID of the injection (FaultID)
    bool injected = false;            // exactly-once activation guard

    // M001 pending-event state
    o3::DynInstPtr pending_inst;
    ThreadID pending_tid = 0;
    InstSeqNum pending_seq = 0;
    Addr pending_pc = 0;
    bool pending_active = false;
    bool pending_released = false;

    // observer state (round 2)
    bool m005_child_committed = false;  // M005 child commit observed
    InstSeqNum m005_child_seq = 0;      // M005 child seq (for commit obs)

    // observer state (round 3 — M001 head-window observation)
    bool m001_head_reached = false;     // target ever seen at ROB head
    bool m001_stall_active = false;     // target at head && !canCommit
    bool m001_target_committed = false; // target commit/retire observed
    Tick m001_last_snap_tick = 0;       // per-cycle snapshot dedup
    InstSeqNum m001_last_head_seq = -2; // last observed head seq (dedup)

    // observer state (round 3 — M005 IQ/LSQ victim counting)
    unsigned m005_iq_squashed = 0;      // IQ victims in current recovery
    unsigned m005_lsq_squashed = 0;     // LSQ victims in current recovery
};

} // namespace gem5

#endif // __CPU_O3_CHAOS_ROBFAULT_HH__
