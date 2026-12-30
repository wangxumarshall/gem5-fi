/*
 * DISP v2 Dispatch fault injector + full propagation tracer.
 * Models: M001 IQ_ADMISSION_ALTERNATE, M002 LQ_FALSE_FULL_ONE_DECISION,
 *         M003 IQ_FALSE_FULL_ONE_DECISION.
 * Deterministic; one mutation per run; timing over ALL eligible decision
 * events (no post-hoc commit/squash filtering).
 */
#ifndef __CPU_O3_DISP_FI_HH__
#define __CPU_O3_DISP_FI_HH__
#include <cstdint>
#include <string>
#include "base/types.hh"
#include "cpu/inst_seq.hh"
#include "cpu/o3/dyn_inst_ptr.hh"
namespace gem5 { namespace o3 {
class IQUnit;
class DynInst;
class DispFI {
  public:
    static bool enabled();
    static bool isTarget(const DynInst *inst);
    static void setDispatchContext(DynInst *inst, ThreadID tid,
                                   const char *status, InstSeqNum head);
    static int iqRouteDecision(DynInst *inst, int normal_idx, int alt_idx,
                               unsigned normal_free, unsigned alt_free,
                               int num_iq, int op_class, uint64_t fu_capable);
    static unsigned admissionQuery(IQUnit *iq, DynInst *inst,
                                   unsigned raw_free, bool capable);
    static bool lqFullDecision(DynInst *inst, bool raw_full,
                               uint64_t lq_free, uint64_t iq_free);
    static void onSrcRename(DynInst *inst, ThreadID tid);
    static void onDestRename(DynInst *inst, ThreadID tid);
    static void onIQInsert(DynInst *inst, int iq_idx);
    static void onBlock(ThreadID tid, const char *reason, const DynInst *inst);
    static void onBlockFeedback(ThreadID tid, const DynInst *inst,
                                const char *reason);
    static void onSkidInsertInst(DynInst *inst);
    static void onUnblock(ThreadID tid);
    static void onSkidRemove(DynInst *inst);
    static void onLQInsert(DynInst *inst, int64_t lq_idx);
    static void onIssue(DynInst *inst, int iq_idx, int fu_idx);
    static void onExecute(DynInst *inst);
    static void onWriteback(DynInst *inst);
    static void onCommit(DynInst *inst);
    static void onBranchSquash(DynInst *inst, ThreadID tid);
    static void onSquash(DynInst *inst, const char *reason);
    static void onSquashRange(ThreadID tid, InstSeqNum done, const char *reason);
    static void finish();
};
}}
#endif
