from m5.params import *
from m5.SimObject import SimObject

class CHAOSBPUFI(SimObject):
    type = 'CHAOSBPUFI'
    cxx_class = 'gem5::CHAOSBPUFI'
    cxx_header = "cpu/o3/CHAOSBPU/CHAOSBPUFI.hh"

    cpu = Param.BaseCPU(NULL, "Target CPU (must be an O3CPU)")

    mutationEnabled = Param.Bool(False,
        "Master mutation switch. False = count-only (no mutation).")
    model = Param.String("NONE",
        "Fault model: M001..M005 (NONE = passive/no injection)")
    sampleRunID = Param.String("", "Unique sample run id (trace identity)")
    contextID = Param.String("", "Context id C01..C05")
    timingID = Param.String("", "Timing id T01..T03 (or CTRL / COUNT)")
    predictor = Param.String("", "Predictor echo (TournamentBP / LocalBP)")
    targetOrdinal = Param.UInt64(0,
        "1-based eligible-event ordinal to inject at; 0 = never inject")
    targetBranchPC = Param.UInt64(0, "Frozen static target branch PC")
    retBranchPC = Param.UInt64(0,
        "M004: the paired RET instruction PC (for consumption observation); "
        "0 = none")
    goodTarget = Param.UInt64(0, "GOOD target address (eligibility + trace)")
    altTarget = Param.UInt64(0, "ALT target address (M003/M004)")
    actualDirTaken = Param.Bool(True,
        "M002: frozen actual direction of the target B.cond")
    traceFile = Param.String("", "Absolute path to JSONL trace output")
    outerBranchPC = Param.UInt64(0,
        "C05: the outer conditional branch PC (speculation boundary, "
        "observation only; 0 = none)")
    watchAddrs = VectorParam.UInt64([],
        "Explicit trace watch-list addresses (outer taken/decoy, outer "
        "fall-through, wrong-path and correct-path key instruction PCs)")
