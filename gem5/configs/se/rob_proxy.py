# rob_proxy.py — ROB/Commit unit formal fault-injection experiment config
# (ROB-M001..M005, 5x5x3 matrix).
#
# Minimal O3 SE config mirroring the ooo_proxy.py north-star platform
# (width=4 all stages, ROB=128, PRF int128/fp192/vec48, 2.6GHz, 64KiB L1 /
# 512KiB L2) PLUS one CHAOSROBFault injector (frozen model) and one
# read-only CHAOSCommitTrace v2 (the propagation-chain backbone: per-commit
# phys-register tags/values + source triples + squash lines).
#
# No other CHAOS injector is attached: the old 16-injector set is OFF by
# construction here, so the ROB fault is the sole mutation source.
#
# USAGE:
#   gem5.opt --outdir=<dir> configs/se/rob_proxy.py --cmd=<bin> \
#       --model=m001 [--count_only] [--events_to_skip=K] \
#       [--target_pc=0x...] [--target_op=add] [--alt_pc=0x...] \
#       [--ctrace] [--maxinsts=0]

import argparse
import m5
from m5.objects import CHAOSROBFault, CHAOSCommitTrace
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

OOO = {
    "rob": 128,
    "phys_int": 128,
    "phys_float": 192,
    "phys_vec": 48,
    "clk": "2.6GHz",
}

p = argparse.ArgumentParser()
p.add_argument("--cmd", required=True, help="static AArch64 workload ELF")
p.add_argument("--maxinsts", type=int, default=0)
p.add_argument("--rob", type=int, default=OOO["rob"])
p.add_argument("--phys_int", type=int, default=OOO["phys_int"])
p.add_argument("--phys_float", type=int, default=OOO["phys_float"])
p.add_argument("--phys_vec", type=int, default=OOO["phys_vec"])
# CHAOSROBFault args
p.add_argument("--model", default="m001",
               choices=["m001", "m002", "m003", "m004", "m005"])
p.add_argument("--count_only", action="store_true")
p.add_argument("--events_to_skip", type=lambda x: int(x, 0), default=0)
p.add_argument("--target_pc", type=lambda x: int(x, 0), default=0)
p.add_argument("--target_op", default="")
p.add_argument("--delay_cycles", type=int, default=8)
p.add_argument("--alt_pc", type=lambda x: int(x, 0), default=0)
p.add_argument("--child_seq", type=lambda x: int(x, 0), default=0)
p.add_argument("--child_pc", type=lambda x: int(x, 0), default=0)
# CHAOSCommitTrace args (propagation backbone)
p.add_argument("--ctrace", action="store_true")
p.add_argument("--ctrace_file", default="commit_trace.csv.gz")
args = p.parse_args()

cache_hierarchy = PrivateL1PrivateL2CacheHierarchy(
    l1d_size="64KiB", l1i_size="64KiB", l2_size="512KiB",
)
memory = SingleChannelDDR3_1600("1GiB")
processor = SimpleProcessor(cpu_type=CPUTypes.O3, num_cores=1, isa=ISA.ARM)
core0 = processor.get_cores()[0]
cpu0 = core0.core

# north-star O3 microarchitecture params
cpu0.fetchWidth = 4
cpu0.decodeWidth = 4
cpu0.renameWidth = 4
cpu0.issueWidth = 4
cpu0.dispatchWidth = 4
cpu0.commitWidth = 4
cpu0.numROBEntries = args.rob
cpu0.numPhysIntRegs = args.phys_int
cpu0.numPhysFloatRegs = args.phys_float
cpu0.numPhysVecRegs = args.phys_vec

board = SimpleBoard(
    clk_freq=OOO["clk"],
    processor=processor,
    memory=memory,
    cache_hierarchy=cache_hierarchy,
)
board.set_se_binary_workload(binary=FileResource(args.cmd, override=True))

if args.maxinsts:
    cpu0.max_insts_any_thread = args.maxinsts

# CHAOSROBFault — the sole fault injector.
board.chaos_robfault = CHAOSROBFault(
    cpu=cpu0,
    model=args.model,
    countOnly=args.count_only,
    eventsToSkip=args.events_to_skip,
    targetPc=args.target_pc,
    targetOp=args.target_op,
    delayCycles=args.delay_cycles,
    altPc=args.alt_pc,
    childSeq=args.child_seq,
    childPc=args.child_pc,
    writeLog=True,
    traceFile="rob_fault_events.csv",
)

# CHAOSCommitTrace v2 — read-only propagation backbone.
if args.ctrace:
    board.chaos_ctrace = CHAOSCommitTrace(
        cpu=cpu0,
        traceFile=args.ctrace_file,
        writeLog=True,
        v2=True,
    )

simulator = Simulator(board=board, full_system=False)
simulator.run()
# ROB experiment: capture the structured exit event's cause/code (M002 Oracle:
# the SVC exit code is the committed X0 value read via ThreadContext::getReg ->
# CPU::getArchReg -> commitRenameMap.lookup).
try:
    cause = simulator.get_last_exit_event_cause()
    code = simulator.get_last_exit_event_code()
    print(f"ROB_EXIT_CAUSE={cause}")
    print(f"ROB_EXIT_CODE={code}")
except Exception as e:
    print(f"ROB_EXIT_CAPTURE_FAILED={e}")