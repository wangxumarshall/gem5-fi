/*
 * RNU deterministic fault injector + full propagation tracer (clean start).
 * No randomness. One mutation per run, gated by an eligible-event ordinal.
 */
#ifndef __CPU_O3_RNU_FI_HH__
#define __CPU_O3_RNU_FI_HH__

#include <cstdint>
#include <string>
#include "base/types.hh"
#include "cpu/inst_seq.hh"
#include "cpu/o3/dyn_inst_ptr.hh"
#include "cpu/reg_class.hh"

namespace gem5 {
class PhysRegId;
using PhysRegIdPtr = PhysRegId *;
namespace o3 {
class Rename;
class DeferredReleaseEvent;

class RNUI
{
  public:
    static bool enabled();
    static void onBeforeSrcRename(Rename *, const DynInstPtr &, ThreadID);
    static void onAfterSrcRename(Rename *, const DynInstPtr &, ThreadID);
    static void onAfterDestRename(Rename *, const DynInstPtr &, ThreadID);
    static void onEndRenameBatch(Rename *, ThreadID);
    static void onCanRenameBlock(Rename *, const DynInstPtr &, ThreadID);
    static bool onSquashHistoryEntry(Rename *, ThreadID, InstSeqNum,
                                     const RegId &, PhysRegIdPtr,
                                     PhysRegIdPtr, bool, InstSeqNum, Addr);
    static bool maybeDeferRelease(Rename *, ThreadID, InstSeqNum,
                                  const RegId &, PhysRegIdPtr);
    static void noteSquashSignal(bool, ThreadID, InstSeqNum, InstSeqNum, Addr);
    static void clearSquashSignal();
    static void onAlloc(int, PhysRegIdPtr);
    static void onFree(int, PhysRegIdPtr);
    static void onSrcRead(DynInst *, int, PhysRegIdPtr, uint64_t);
    static void onExecute(DynInst *, bool);
    static void onWriteback(DynInst *);
    static void onSquashInst(DynInst *);
    static void onCommit(DynInst *);
    static void fireDeferred(DeferredReleaseEvent *);
};
} // namespace o3
} // namespace gem5
#endif
