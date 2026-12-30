#ifndef __CPU_O3_CHAOS_IQ_HH__
#define __CPU_O3_CHAOS_IQ_HH__

#include <array>
#include <deque>
#include <map>
#include <random>
#include <string>
#include <unordered_map>
#include <vector>

#include "params/CHAOSIQ.hh"
#include "sim/sim_object.hh"
#include "sim/eventq.hh"
#include "base/output.hh"
#include "base/types.hh"
#include "cpu/base.hh"
#include "cpu/o3/dyn_inst_ptr.hh"
#include "cpu/op_class.hh"          // OpClass (W5.12 D55 fu-class misroute)
#include "cpu/reg_class.hh"         // RegClassType (W7.4 targetClass)

namespace gem5 { namespace o3 { class CPU; } }
namespace gem5 { namespace o3 { class InstructionQueue; } }
namespace gem5 { namespace o3 { class FUPool; } }
class PCStateBase;

namespace gem5
{

struct ISUProducerInfo
{
    uint64_t seq = 0;
    uint64_t epoch = 0;
    uint64_t insertEventId = 0;
    uint64_t executeEventId = 0;
    uint64_t writebackEventId = 0;
    Tick insertTick = 0;
    Tick executeTick = 0;
    Tick writebackTick = 0;
    bool executed = false;
    bool writtenBack = false;
    bool scalarValid = false;
    uint64_t scalarValue = 0;
    bool vecValid = false;
    std::array<uint8_t, 256> vecValue{};
};

class CHAOSIQ;

class ISUPendingWakeEvent : public Event
{
  public:
    ISUPendingWakeEvent(CHAOSIQ *owner, const o3::DynInstPtr &consumer,
                        int srcIdx, uint64_t physTag, uint64_t epoch,
                        uint64_t eventId, Tick dueTick);
    void process() override;
    const char *description() const override
    { return "ISU M002 pending wake release"; }

    CHAOSIQ *owner = nullptr;
    o3::DynInstPtr consumer;
    int srcIdx = -1;
    uint64_t physTag = 0;
    uint64_t epoch = 0;
    uint64_t eventId = 0;
    Tick dueTick = 0;
    Tick releaseTick = 0;
    bool released = false;
    bool cancelled = false;
};

class CHAOSIQ : public SimObject
{
  public:
    CHAOSIQ(const CHAOSIQParams &p);
    ~CHAOSIQ();

    void startup() override;  // self-attach to InstructionQueue.chaosIQ

    // Called from InstructionQueue::wakeDependents at the START. If
    // wake_omit and the RNG fires, returns true (the caller SKIPS the
    // wakeup broadcast — one dropped wake). Otherwise false (normal wake).
    bool shouldOmitWake(ThreadID tid, const o3::DynInstPtr &completed_inst);

    // §2.5 F5 src_ready_bitflip (Phase 4.3, method3 wrong-source wakeup):
    // GATE only — the dependency-graph surgery (pop a not-ready dependent
    // from a different reg's chain, markSrcRegReady, addIfReady) lives in
    // InstructionQueue::wakeDependents, which owns dependGraph/addIfReady/
    // scoreboard (no internals exposed). Returns true = inject this event.
    bool shouldWrongSourceWake(ThreadID tid,
                               const o3::DynInstPtr &completed_inst);

    // §2.5 F6 wake_phase (Phase 4.3, method3 phase collapse): GATE only —
    // the caller skips this broadcast now and re-issues it after
    // |phase_offset| cycles via its own scheduled event. Delay only
    // (advance = wake in the past = no-op; documented E3 proxy limit).
    bool shouldDelayWake(ThreadID tid, const o3::DynInstPtr &completed_inst);

    // F6: the configured delay in cycles (InstructionQueue reads it when
    // scheduling the DelayedWakeEvent).
    int phaseOffset() const { return phase_offset; }

    // ------------------------------------------------------------------
    // W5.10-W5.11 (ooo 04-design-matrix D47-D54, Int Dispatch/ROB — the
    // Int-IQ entry's ready bit / source-tag field) and the W7.4 FP/SIMD
    // twins (D86-D91 — same fields, targetClass=vec: VecRegClass slots,
    // [0, numVecPhysRegs) tag domain; scalar FP + FP SIMD + integer SIMD
    // all rename onto VecRegClass on AArch64). Hooks live in
    // InstructionQueue (insert / wakeDependents / the issue loop); the
    // surgery below is DynInst-level so CHAOSIQ owns it directly.

    // Called from InstructionQueue::insert AFTER the entry is linked and
    // BEFORE addToDependents: corrupt ONE target-class source TAG of the
    // entry being written (tag_swap D50/D87 / tag_bitflip D51/D88 /
    // tag_bitflip2 D52/D89 / tag_stuck D53/D90 / tag_stale_read D54/D91).
    // The surgery is renameSrcReg(slot, otherPhysRegId) — the dependency
    // graph, the scoreboard check and the ISSUE-TIME OPERAND READ
    // (DynInst::getRegOperand reads renamedSrcIdx, dyn_inst.hh) all
    // follow the corrupted tag: the entry waits for / reads the WRONG
    // physreg, the faithful CAM-tag-mismatch realization.
    // Returns true if this insert was corrupted.
    bool maybeCorruptTag(ThreadID tid, const o3::DynInstPtr &inst);

    // Called from InstructionQueue::insert BEFORE addToDependents:
    // D47/D86 ready_early — force ONE not-yet-ready target-class source
    // slot's ready bit (markSrcRegReady(idx): per-slot bit + counter).
    // The per-slot bit keeps the entry OFF that slot's dependency chain
    // (no later wake can re-mark it — the double-issue assert is
    // impossible); if the counter completes the entry, the normal
    // addIfReady path queues it this very insert and it issues reading a
    // not-yet-written physreg (stale value, the "状态位撒谎" silent-SDC
    // family).
    void maybeReadyEarly(ThreadID tid, const o3::DynInstPtr &inst);

    // Called from the wakeDependents dependent loop for EACH popped
    // dependent: D48/D49 ready_never(_event) — return true to SUPPRESS
    // this markSrcRegReady + addIfReady (the operand value IS ready but
    // the ready bit never sets; the pop consumed the only wake, so the
    // entry is permanently never-ready -> the ROB head blocks -> the ROB
    // fills -> Timeout). D49 additionally requires IQ occupancy > 80%
    // (iq_used*5 > iq_cap*4, the "约 51/64 项" gate — occupancy computed
    // by the caller, which owns the IQUnit counts).
    bool shouldSuppressReadyMark(const o3::DynInstPtr &dep_inst,
                                 RegIndex producer_flat,
                                 unsigned iq_used, unsigned iq_cap);

    // Called from the wakeDependents dependent loop for each popped
    // dependent: D53 tag_stuck consumption evidence — log when the ARMED
    // entry is woken through a chain (the wrong tag actually matched a
    // producer broadcast).
    void noteTagWake(const o3::DynInstPtr &dep_inst, RegIndex chain_flat);

    // Called from the issue loop at the non-mem clearInIQ site: record
    // the departed entry (its src tags) into the bounded D54 ring — the
    // "previous occupant" pool for tag_stale_read.
    void noteIqDeparture(const o3::DynInstPtr &inst);

    // ------------------------------------------------------------------
    // W5.12 (D55, R56): dispatch-port FU-class misroute at the issue
    // site. Called from InstructionQueue::scheduleReadyInsts right
    // before fu_pool->getUnit(); if it fires it rewrites fu_class
    // (IntAlu <-> IntMult, the design's binary ALU-vs-MDU judgment) and
    // the caller uses the MISROUTED class for getUnit/getOpLatency/
    // isPipelined. HONEST SCOPE (spike C, findings.md): gem5's FU index
    // only drives latency/port accounting — the executed VALUE comes
    // from inst->execute() (StaticInst vtable) — so the misroute is a
    // timing/port-occupancy effect with a CORRECT value, never a value
    // corruption; every log line says so.
    void maybeMisrouteFU(const o3::DynInstPtr &issuing_inst,
                         OpClass &fu_class);

    // ------------------------------------------------------------------
    // ISU 5x3 formal experiment hooks. These are separate from the legacy
    // exploratory modes above and are only active for the isu_* modes.
    // The caller (InstructionQueue / IEW / Commit / DynInst) owns the
    // structural state; this injector owns only the frozen fault operation,
    // eligibility counting and the JSONL evidence stream.

    void isuAttach(o3::InstructionQueue *q) { iq = q; }

    // IQ insert: lifecycle trace + M001 eligibility/mutation + producer map.
    void isuOnInsert(ThreadID tid, const o3::DynInstPtr &inst);

    // addToDependents: dependency-registration evidence for each source.
    void isuNoteDependency(const o3::DynInstPtr &inst, int srcIdx,
                           bool localReady, bool globalReady);

    // wakeDependents: M002 target-only 4-cycle release deferral.
    // Returns true when the caller must skip markSrcRegReady+addIfReady.
    bool isuMaybeDeferWake(ThreadID tid, const o3::DynInstPtr &dep,
                           RegIndex destFlat);

    // scheduleReadyInsts: M003 one-traversal skip (no queue mutation).
    bool isuMaybeSkipLoad(const o3::DynInstPtr &inst,
                          unsigned totalIssued, unsigned totalWidth,
                          o3::FUPool *pool);

    // scheduleReadyInsts: post-skip observations (ready-list invariance,
    // reselect of the same DynInst seq).
    void isuNoteSkipAfter(const o3::DynInstPtr &inst,
                          unsigned readySize, uint64_t topSeq);
    void isuNoteReselectIssue(const o3::DynInstPtr &inst);

    // scheduleReadyInsts: M004 local request-category route.
    void isuMaybeRouteFU(const o3::DynInstPtr &inst, OpClass &fuClass,
                         o3::FUPool *pool, unsigned totalIssued,
                         unsigned totalWidth);

    // scheduleReadyInsts: real FU grant / latency / pipeline observation.
    void isuNoteFUGrant(const o3::DynInstPtr &inst, OpClass rawOpClass,
                        OpClass requestClass, int fuIdx, Cycles opLatency,
                        bool pipelined, o3::FUPool *pool);
    void isuNoteFUComplete(const o3::DynInstPtr &inst, int fuIdx,
                           o3::FUPool *pool, bool free);
    void isuNoteFUFree(const o3::DynInstPtr &inst, int fuIdx,
                       o3::FUPool *pool);

    // Execution / writeback / commit / squash lifecycle.
    void isuBeforeExecute(const o3::DynInstPtr &inst);
    void isuAfterExecute(const o3::DynInstPtr &inst);
    void isuWriteback(const o3::DynInstPtr &inst);
    void isuCommit(const o3::DynInstPtr &inst);
    void isuSquash(ThreadID tid, InstSeqNum squashedSeqNum);

    // Branch-resolution evidence (C05). Called at the IEW mispredict site /
    // squashDueToBranch redirect.
    void isuBranchResolve(const o3::DynInstPtr &branch, bool mispredicted,
                          const PCStateBase &predTarget,
                          const PCStateBase &actualTarget,
                          const PCStateBase &redirectTarget,
                          InstSeqNum squashedSeq);

    // LSU evidence (M003). Address/size are the LSQ view; data is the
    // response payload observed at completeDataAccess/writeback.
    void isuLSURequest(const o3::DynInstPtr &inst, bool isLoad, Addr vaddr,
                       unsigned size, unsigned flags);
    void isuLSUExecute(const o3::DynInstPtr &inst, Addr vaddr, Addr paddr,
                       unsigned size);
    void isuLSUResponse(const o3::DynInstPtr &inst, Addr paddr,
                        unsigned size, bool isRead, bool writeback,
                        const uint8_t *data);
    void isuLSUWriteback(const o3::DynInstPtr &inst, Addr paddr,
                         unsigned size, const uint8_t *data);

    // Pending M002 lifecycle (called by ISUPendingWakeEvent / IQ squash).
    void isuReleasePending(ISUPendingWakeEvent *ev);
    void isuCancelPending(ThreadID tid, InstSeqNum squashedSeqNum);

  private:
    enum class Mode {
        WakeOmit, SrcReadyBitflip, WakePhase,
        // W5.10 (D47-D49): the entry's ready bit.
        ReadyEarly, ReadyNever, ReadyNeverEvent,
        // W5.11 (D50-D54): the entry's source-tag field.
        TagSwap, TagBitflip, TagBitflip2, TagStuck, TagStaleRead,
        // W5.12 (D55): FU-class misroute at issue.
        DispatchMisroute,
        // ISU 5x3 formal models.
        M001ReadyEarlyExact, M002WakeDefer4, M003SelectSkipOne, M004FURoute
    };
    static Mode stringToMode(const std::string &s);
    Mode fi_mode;
    BaseCPU *cpu;
    double probability;
    uint64_t first_clock, last_clock;
    int phase_offset;
    uint64_t fault_mask;
    uint64_t max_faults;
    uint64_t faults_injected_count = 0;
    uint64_t rng_seed;
    bool write_log;
    // W7.4 (D86-D91): register-class scope of the ready-bit / tag-field
    // population. IntRegClass = the W5 Int-IQ scope (default); VecRegClass
    // = the FP/SIMD queue (scalar FP + FP SIMD + integer SIMD all rename
    // onto VecRegClass on AArch64 — S/D are the low bits of V, the W1
    // platform finding; FloatRegClass is never renamed).
    RegClassType target_reg_class = IntRegClass;
    // W7.4 D86: optional FP/SIMD opClass filter for the §2.5 wake modes.
    bool fp_only = false;
    // Sampling-bias fix (findings.md Phase 2.2/3.0, same as CHAOSL1DForward
    // 7387649): skip a geometric(p=0.1) number of eligible events before
    // the first injection, so maxFaults=1 lands on a seed-dependent event
    // instead of always the first eligible one (same dynamic instruction
    // every rep on a deterministic stream).
    uint64_t events_to_skip = 0;
    // v1.1 Phase 8.2 uniform sampling (chaos_event_sample.hh): FIXED skip
    // from the driver overrides the legacy geometric(0.1) draw.
    bool count_only = false;         // consume + count, never corrupt
    uint64_t eligible_count = 0;     // CHAOS_ELIGIBLE_COUNT=<n> at teardown

    // W5.11 D53 tag_stuck state (F5): ONE armed entry (by seqNum) + ONE
    // int src slot + ONE bit + polarity. The write-path mask applies at
    // the armed entry's IQ insert (the single write of the tag field —
    // gem5 never rewrites renamedSrcIdx while the entry is IQ-resident,
    // so persistence = value permanence; noteTagWake logs the wrong-chain
    // consumption).
    bool tag_stuck_armed = false;
    uint64_t tag_stuck_sn = 0;
    int tag_stuck_slot = -1;
    int tag_stuck_bit = -1;
    int tag_stuck_polarity = 0;
    uint64_t tag_stuck_wakes = 0;    // wrong-chain wake count (evidence)

    // W5.11 D54 tag_stale_read: bounded ring of recently DEPARTED
    // (issued) entries — the "previous occupant" pool (the D40
    // stale_departed pattern; the DynInstPtr keeps the record readable).
    std::deque<o3::DynInstPtr> tag_departed;

    std::mt19937 rng;
    std::random_device rd;
    OutputStream *log_stream = nullptr;

    // ---- ISU 5x3 run identity / trace ----
    o3::InstructionQueue *iq = nullptr;
    std::string sampleRunId;
    std::string modelId;
    std::string contextId;
    std::string timingId;
    std::string faultId;
    bool faultEnabled = false;
    bool traceEnabled = false;
    bool traceBranch = false;
    bool traceLSU = false;
    std::string traceFile;
    OutputStream *trace_stream = nullptr;
    uint64_t traceEvents = 0;
    uint64_t eventOrder = 0;
    uint64_t eventSeq = 0;
    uint64_t eligibleEvents = 0;
    uint64_t appliedCount = 0;
    uint64_t activationValid = 0;
    uint64_t activationInvalid = 0;
    uint64_t pendingCreated = 0;
    uint64_t pendingReleased = 0;
    uint64_t pendingCancelled = 0;
    uint64_t pendingDangling = 0;
    int m002DelayCycles = 4;
    int m004NormalFuIndex = 0;
    int m004SharedFuIndex = 1;
    Addr targetPc = 0;

    // Producer identity by physical-register flat index (per allocation).
    std::unordered_map<uint64_t, ISUProducerInfo> producerByPhys;
    std::unordered_map<uint64_t, uint64_t> lastEventBySeq;
    uint64_t allocationEpoch = 0;

    // M001 target state.
    uint64_t m001TargetSeq = 0;
    int m001TargetSrc = -1;
    uint64_t m001FaultEventId = 0;
    uint64_t m001ProducerSeq = 0;
    Tick m001ReadTick = 0;
    uint64_t m001ReadEventId = 0;
    bool m001SValid = false;
    uint64_t m001SValue = 0;
    bool m001ResultValid = false;
    uint64_t m001ResultValue = 0;
    bool m001CompareEmitted = false;

    // M003 target state.
    uint64_t m003TargetSeq = 0;
    uint64_t m003SkipEventId = 0;
    bool m003ReselectLogged = false;

    // M004 target state.
    uint64_t m004TargetSeq = 0;
    uint64_t m004RouteEventId = 0;

    // M002 pending events, keyed by EventID.
    std::map<uint64_t, ISUPendingWakeEvent *> pendingWakes;

    // Trace helpers.
    std::string jsonEscape(const std::string &s) const;
    std::string instCommonJson(const o3::DynInstPtr &inst) const;
    std::string regJson(const o3::DynInstPtr &inst, bool src) const;
    std::string valueJson(const o3::DynInstPtr &inst, bool src,
                          int idx) const;
    void emitRaw(const std::string &json);
    void emitEvent(const char *type, const o3::DynInstPtr &inst,
                   const std::string &extra);
    void emitRunEvent(const char *type, const std::string &extra);
    void emitM001Compare(const char *site);
    uint64_t nextEventId();
    Tick cpuPeriod() const;
    std::string opClassName(OpClass oc) const;
    bool isM001Mode() const { return fi_mode == Mode::M001ReadyEarlyExact; }
    bool isM002Mode() const { return fi_mode == Mode::M002WakeDefer4; }
    bool isM003Mode() const { return fi_mode == Mode::M003SelectSkipOne; }
    bool isM004Mode() const { return fi_mode == Mode::M004FURoute; }
    bool isISUFormalMode() const
    { return isM001Mode() || isM002Mode() || isM003Mode() || isM004Mode(); }

    bool inWindow();
    // shared gates for the insert/wake/issue-site hooks: window +
    // max_faults + probability + the events_to_skip discipline. Returns
    // true when the injection may fire.
    bool gateEligible();
    // W7.4: source slots of inst in the TARGET register class (the
    // tag-field scope — IntRegClass for the W5 Int-IQ modes, VecRegClass
    // for the W7.4 FP/SIMD twins D86-D91).
    int collectSrcSlots(const o3::DynInstPtr &inst,
                        std::vector<int> &slots);
    // W7.4 class helpers: the tag index domain and the PhysRegId factory
    // of the target class (intPhysRegId / vecPhysRegId, regfile.hh).
    int numTargetPhysRegs(o3::CPU *o3cpu);
    PhysRegIdPtr targetPhysRegId(o3::CPU *o3cpu, int idx);
    const char *targetClassName();
    // W7.4 D86: the FP/SIMD opClass filter (Float* ∪ SimdFloat*, the
    // CHAOSFPU §2.6 isFpOpClass convention) for the §2.5 wake modes.
    static bool isFpOpClass(OpClass oc);
};

} // namespace gem5

#endif // __CPU_O3_CHAOS_IQ_HH__
