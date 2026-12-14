/*
 * DISP deterministic Dispatch fault injector + propagation tracer.
 *
 * Covers the three frozen Dispatch models:
 *   DISP-M001 IQ_ADMISSION_ALTERNATE      (InstructionQueue::insert owner swap)
 *   DISP-M002 LQ_FALSE_FULL_ONE_DECISION  (IEW::dispatchInsts lqFull predicate)
 *   DISP-M003 IQ_FALSE_FULL_ONE_DECISION  (IQUnit::numFreeEntries admission)
 *
 * Deterministic: no RNG. One mutation per run, gated by the ordinal of the
 * model-specific eligible Dispatch decision event. Control/prescan runs use
 * the identical code path with role != fault, so mutation_apply_count == 0.
 *
 * All state is process-global; single-core single-thread campaign.
 */
#ifndef __CPU_O3_DISP_FI_HH__
#define __CPU_O3_DISP_FI_HH__

#include <cstdint>
#include <string>

#include "base/types.hh"
#include "cpu/inst_seq.hh"
#include "cpu/o3/dyn_inst_ptr.hh"

namespace gem5 {
namespace o3 {

class IQUnit;
class DynInst;

class DispFI
{
  public:
    static bool enabled();
    static bool isTarget(const DynInst *inst);

    // M001: normal_idx = findIQ's native choice, alt_idx = another legal IQ
    // (or -1). Returns the IQ index actually used for insertion. Only the
    // fault role, only the gated eligible ordinal, at most once.
    static int iqRouteDecision(DynInst *inst, int normal_idx, int alt_idx,
                               unsigned normal_free, unsigned alt_free,
                               int num_iq, int op_class, uint64_t fu_capable);

    // M003: called from IQUnit::numFreeEntries(inst). Returns the free-entry
    // value the admission caller should "see". raw_free is the truthful
    // value; capability is the OpClass/FU check outcome.
    static unsigned admissionQuery(IQUnit *iq, DynInst *inst,
                                   unsigned raw_free, bool capable);

    // M002: called from IEW::dispatchInsts at the lqFull predicate. Returns
    // the effective predicate value.
    static bool lqFullDecision(DynInst *inst, bool raw_full,
                               uint64_t lq_free, uint64_t iq_free,
                               int dispatch_index);

    // Downstream propagation nodes.
    static void onIQInsert(DynInst *inst, int iq_idx);
    static void onBlock(ThreadID tid, const char *reason, const DynInst *inst);
    static void onUnblock(ThreadID tid);
    static void onSkidInsert(ThreadID tid, unsigned n);
    static void onLQInsert(DynInst *inst, int64_t lq_idx);
    static void onIssue(DynInst *inst, int iq_idx, int fu_idx);
    static void onWriteback(DynInst *inst);
    static void onCommit(DynInst *inst);
    static void onSquash(DynInst *inst, const char *reason);
    static void onSquashRange(ThreadID tid, InstSeqNum done, const char *reason);
    static void finish();

};

} // namespace o3
} // namespace gem5
#endif
