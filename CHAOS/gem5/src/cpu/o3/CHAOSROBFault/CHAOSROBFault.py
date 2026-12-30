from m5.params import *
from m5.SimObject import SimObject

# CHAOSROBFault — ROB/Commit unit formal fault-injection experiment
# (authoritative plan gem5-fi-ROB-Final-Paper-Experiment-Plan.xlsx, models
# ROB-M001..M005, 5x5x3 context/timing matrix).
#
# ONE module, five frozen models selected by `model`:
#   m001 DEFER_READY_8        Commit::markCompletedInsts -> setCanCommit()
#                             bounded +delayCycles gem5 cycle delay.
#   m002 SUBSTITUTE_COMMITTED_TAG  Commit::commitHead renameMap setEntry:
#                             commit map[X0] published as X19's Palt.
#   m003 SUPPRESS_TARGET_BRK  Commit::commitHead SoftwareBreakpoint pending
#                             Fault -> NoFault (precise PC/imm/seq gate).
#   m004 SUBSTITUTE_REDIRECT_PC  Commit::commit branch-recovery PCState ->
#                             full PCState replaced with ALT landing.
#   m005 EXTEND_SQUASH_CUTOFF Commit::commit squash cutoff = child.seq
#                             (branch.seq + 1), keep first wrong-path MOV.
#
# Deterministic event selection (N/A_DETERMINISTIC): the driver first runs
# countOnly to learn the eligible-event count N, then passes eventsToSkip =
# K-1 (K = ceil(p*N)) so the single fault lands on the K-th eligible event.
# countOnly mode consumes eligible events WITHOUT injecting and prints
#   CHAOS_CLIP_ELIGIBLE_COUNT=<n>
# on stdout at end of sim (parsed by the prescan driver).
class CHAOSROBFault(SimObject):
    type = 'CHAOSROBFault'
    cxx_class = 'gem5::CHAOSROBFault'
    cxx_header = "cpu/o3/CHAOSROBFault/CHAOSROBFault.hh"

    cpu = Param.BaseCPU(NULL, "Target CPU (must be an O3CPU)")

    model = Param.String("m001",
        "frozen fault model: m001|m002|m003|m004|m005")

    countOnly = Param.Bool(False,
        "consume eligible events without injecting; print "
        "CHAOS_CLIP_ELIGIBLE_COUNT=<n> at end of sim")

    eventsToSkip = Param.UInt64(0,
        "skip the first N eligible events before injecting (0 = first)")

    targetPc = Param.UInt64(0,
        "exact target instruction PC gate (0 = gate by targetOp only)")

    targetOp = Param.String("",
        "target instruction opcode name substring gate ('' = any)")

    delayCycles = Param.UInt32(8,
        "m001: bounded canCommit delay in gem5 CPU cycles")

    altPc = Param.UInt64(0,
        "m004: ALT landing PC (4-byte aligned, same ELF/EL/state)")

    childSeq = Param.UInt64(0,
        "m005: expected child.seq (branch.seq+1); 0 = derive from branch")

    childPc = Param.UInt64(0,
        "m005: expected child PC (the target_<ctx>_child MOV X20,X21 symbol); "
        "0 = no identity gate. When set, a branch is eligible ONLY if the "
        "child at branch.seq+1 is at this PC (frozen 'first wrong-path MOV "
        "child' predicate).")

    writeLog = Param.Bool(True,
        "write the structured fault-event trace (rob_fault_events.csv)")

    traceFile = Param.String("rob_fault_events.csv",
        "fault-event trace output (relative to --outdir)")
