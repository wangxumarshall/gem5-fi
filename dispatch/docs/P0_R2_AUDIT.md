# Dispatch v2 P0 Audit (Round 2)

- v1 evidence: /home/sdc/gem5-fi-Dispatch/Dispatch_Final_Propagation_Evidence_0101.zip
- v1 source branch dispatch-exp (commit 2c0627a) preserved untouched.
- v2 isolated copy: /home/sdc/gem5-fi-Dispatch/v2/working/gem5, branch dispatch-exp-v2.
- gem5 25.1.0.1, AArch64 SE O3, single core/thread.

## v1 defects corrected in v2
1. Timing over committed subset -> v2 all eligible decisions, ceil(0.1/0.5/0.9*N).
2. PRF map keyed only by phys idx -> v2 per-arch version + per-version producer and
   rename-time edges, squash invalidation.
3. Thread-level skid/unblock -> v2 per-instruction dispatch lifecycle events.
4. No execution values / branch data -> v2 ISSUE/EXECUTE/WB values, EA, LQ idx,
   BRANCH_COMMIT/SQUASH with predicted/actual direction/target.
5. Coarse causal parents -> v2 typed EdgeKind PROC/DATA/RES/CTRL.
6. Global duplicate claim needed all-instruction monitoring -> v2 emits
   IQ_INSERT_ALL / LQ_INSERT_ALL markers.

## Verified hook locations (v2 working copy)
- inst_queue.cc: 194 admissionQuery (M003), 712 iqRouteDecision (M001),
  722 onIQInsert, 1059 onIssue, 1514 onSquash.
- iew.cc: 446 onSquashRange, 485 onBranchSquash, 644 onSkidInsertInst,
  775 onUnblock, 914 setDispatchContext, 919 onSkidRemove, 965/994 onBlock,
  966/996 onBlockFeedback, 983 lqFullDecision (M002), 1299 onExecute, 1442 onWriteback.
- rename.cc: 752 onSrcRename, 767 onDestRename.
- commit.cc: 979 onSquash (retire squashed), 1011 onCommit.
- lsq.cc: 278 onLQInsert.

## M003 call chain re-verified
IQUnit::numFreeEntries(inst) -> InstructionQueue::numFreeEntries(inst) ->
InstructionQueue::isFull(inst) -> IEW::dispatchInsts block -> skid -> retry.
Single-IQ topology; one-shot false-full; same DynInstSeqNum retried.
