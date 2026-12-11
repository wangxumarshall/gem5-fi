# CHAOSIDUFI — IDU (Instruction Decode Unit) deterministic single-shot fault
# injector for the IDU 5-model / 5-context / 3-timing experiment.
#
# Five frozen models (Excel 3.最终5模型矩阵 / 17_Context_5x5):
#   M001 ADD_LEAF_TO_SUB            decodeAddSub AddXSReg -> private SubXSReg
#   M002 ARCH_SRC_RN_SUBSTITUTE     private StaticInst Rn srcRegIdx X11 -> X13
#   M003 LDP_WB_UOP_IMM_PLUS8       post-index LDP writeback uop imm d -> d+8
#   M004 DECODE_FALSE_SERIALIZE_BEFORE  target DynInst SerializeBefore false->true
#   M005 FALSE_UNKNOWN64_NOP        legal NOP -> private Unknown64 (FS only)
#
# M001-M004 run in SE; M005 requires ARM FullSystem EL1.
from m5.params import *
from m5.SimObject import SimObject

class CHAOSIDUFI(SimObject):
    type = 'CHAOSIDUFI'
    cxx_class = 'gem5::CHAOSIDUFI'
    cxx_header = "cpu/o3/CHAOSIDU/CHAOSIDUFI.hh"

    cpu = Param.BaseCPU(NULL, "Target CPU (must be an O3CPU)")
    mutationEnabled = Param.Bool(False, "True = apply the single mutation; "
                                      "False = count-only")
    model = Param.String("NONE", "M001..M005 or NONE (passive)")
    sampleRunID = Param.String("", "unique sample run id")
    contextID = Param.String("", "C01..C05")
    timingID = Param.String("", "T01/T02/T03/CTRL/COUNT")
    targetOrdinal = Param.UInt64(0, "1-based eligible ordinal to inject at; "
                                    "0 = count-only")
    targetPC = Param.UInt64(0, "frozen static target instruction PC")
    traceFile = Param.String("", "absolute JSONL trace path (empty = no trace)")
