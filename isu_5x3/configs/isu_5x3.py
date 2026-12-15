# isu_5x3.py — controlled AArch64 O3 SE harness for the ISU 5x3 experiment.
#
# One board, one core, one thread. The injector is attached only through the
# explicit CHAOSIQ SimObject below; no legacy CHAOS mutator is instantiated.
# The M004 run uses a controlled FUPool:
#   index 0: ordinary IntALU      IntAlu opLat=1, pipelined, count=1
#   index 1: SharedIntAluMult     IntAlu opLat=2 + IntMult opLat=3, both
#                                 pipelined, count=1 (the only IntMult unit)
#   memory ports + System are included only because the SE binary needs to
#   load/store and exit; they do not provide IntMult.

import argparse
import m5
from m5.objects import (
    CHAOSIQ, FUPool, FUDesc, OpDesc, RdWrPort, System_Unit,
)
from gem5.components.boards.simple_board import SimpleBoard
from gem5.components.cachehierarchies.classic.private_l1_private_l2_cache_hierarchy import (
    PrivateL1PrivateL2CacheHierarchy,
)
from gem5.components.memory import SingleChannelDDR3_1600
from gem5.components.processors.simple_processor import SimpleProcessor
from gem5.components.processors.cpu_types import CPUTypes
from gem5.isas import ISA
from gem5.resources.resource import FileResource
from gem5.simulate.simulator import Simulator


class ISU_IntALU(FUDesc):
    opList = [OpDesc(opClass="IntAlu", opLat=1, pipelined=True)]
    count = 1


class ISU_SharedIntAluMult(FUDesc):
    opList = [
        OpDesc(opClass="IntAlu", opLat=2, pipelined=True),
        OpDesc(opClass="IntMult", opLat=3, pipelined=True),
    ]
    count = 1


def make_m004_fupool():
    return FUPool(FUList=[
        ISU_IntALU(),
        ISU_SharedIntAluMult(),
        RdWrPort(count=1),
        System_Unit(count=1),
    ])


p = argparse.ArgumentParser()
p.add_argument("--cmd", required=True)
p.add_argument("--args", default="")
p.add_argument("--run-id", required=True)
p.add_argument("--model", required=True, choices=["M001", "M002", "M003", "M004"])
p.add_argument("--context", required=True, choices=["C01", "C02", "C03", "C04", "C05"])
p.add_argument("--timing", default="N/A", choices=["N/A", "T01", "T02", "T03"])
p.add_argument("--fault-id", default="N/A")
p.add_argument("--fault-enabled", action="store_true")
p.add_argument("--count-only", action="store_true")
p.add_argument("--event-skip", type=int, default=0)
p.add_argument("--trace", action="store_true")
p.add_argument("--trace-branch", action="store_true")
p.add_argument("--trace-lsu", action="store_true")
p.add_argument("--trace-file", default="isu_trace.jsonl")
p.add_argument("--m004-pool", action="store_true")
p.add_argument("--m004-normal-fu", type=int, default=0)
p.add_argument("--m004-shared-fu", type=int, default=1)
p.add_argument("--target-pc", type=lambda x: int(x, 0), default=0)
p.add_argument("--m002-delay", type=int, default=4)
p.add_argument("--maxinsts", type=int, default=0)
p.add_argument("--clk", default="2.6GHz")
p.add_argument("--rob", type=int, default=128)
p.add_argument("--phys-int", type=int, default=128)
p.add_argument("--phys-float", type=int, default=192)
p.add_argument("--phys-vec", type=int, default=64)
p.add_argument("--width", type=int, default=4)
args = p.parse_args()

cache_hierarchy = PrivateL1PrivateL2CacheHierarchy(
    l1d_size="64KiB", l1i_size="64KiB", l2_size="512KiB",
)
memory = SingleChannelDDR3_1600("1GiB")
processor = SimpleProcessor(cpu_type=CPUTypes.O3, num_cores=1, isa=ISA.ARM)
cpu0 = processor.get_cores()[0].core

cpu0.fetchWidth = args.width
cpu0.decodeWidth = args.width
cpu0.renameWidth = args.width
cpu0.issueWidth = args.width
cpu0.dispatchWidth = args.width
cpu0.commitWidth = args.width
cpu0.numROBEntries = args.rob
cpu0.numPhysIntRegs = args.phys_int
cpu0.numPhysFloatRegs = args.phys_float
cpu0.numPhysVecRegs = args.phys_vec
if args.m004_pool:
    # The IQUnit owns the pool actually used by scheduleReadyInsts()
    # (cpu.instQueues[iq].fuPool); cpu.fuPool is a separate SimObject
    # parameter. Use two identical pools so both views describe the same
    # controlled topology without sharing a SimObject between parents.
    cpu0.fuPool = make_m004_fupool()
    for iq in cpu0.instQueues:
        iq.fuPool = make_m004_fupool()

board = SimpleBoard(
    clk_freq=args.clk,
    processor=processor,
    memory=memory,
    cache_hierarchy=cache_hierarchy,
)
board.set_se_binary_workload(binary=FileResource(args.cmd, override=True))

mode = {
    "M001": "m001_ready_early_exact",
    "M002": "m002_wake_defer_4",
    "M003": "m003_select_skip_one",
    "M004": "m004_fu_route",
}[args.model]

iq = CHAOSIQ(
    cpu=cpu0,
    mode=mode,
    probability=1.0,
    firstClock=0,
    lastClock=0,
    maxFaults=1,
    rngSeed=1,
    writeLog=True,
    eventsToSkip=args.event_skip,
    countOnly=(args.count_only or not args.fault_enabled),
    sampleRunId=args.run_id,
    modelId=args.model,
    contextId=args.context,
    timingId=args.timing,
    faultId=args.fault_id,
    faultEnabled=args.fault_enabled,
    traceEnabled=args.trace,
    traceBranch=args.trace_branch,
    traceLSU=args.trace_lsu,
    traceFile=args.trace_file,
    m002DelayCycles=args.m002_delay,
    m004NormalFuIndex=args.m004_normal_fu,
    m004SharedFuIndex=args.m004_shared_fu,
    targetPc=args.target_pc,
)
board.isu_injector = iq

if args.maxinsts:
    cpu0.max_insts_any_thread = args.maxinsts

simulator = Simulator(board=board, full_system=False)
simulator.run()
