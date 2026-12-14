"""Minimal AArch64 SE config for the clean-start RNU experiment."""
import argparse
from gem5.components.boards.simple_board import SimpleBoard
from gem5.components.cachehierarchies.classic.private_l1_private_l2_cache_hierarchy import (
    PrivateL1PrivateL2CacheHierarchy,
)
from gem5.components.memory import SingleChannelDDR3_1600
from gem5.components.processors.cpu_types import CPUTypes
from gem5.components.processors.simple_processor import SimpleProcessor
from gem5.isas import ISA
from gem5.resources.resource import BinaryResource
from gem5.simulate.simulator import Simulator

p = argparse.ArgumentParser()
p.add_argument("--cmd", required=True)
p.add_argument("--maxinsts", type=int, default=0)
p.add_argument("--max_ticks", type=int, default=0)
args = p.parse_args()

cache = PrivateL1PrivateL2CacheHierarchy(
    l1d_size="32KiB", l1i_size="32KiB", l2_size="256KiB",
)
board = SimpleBoard(
    clk_freq="2.6GHz",
    processor=SimpleProcessor(cpu_type=CPUTypes.O3, num_cores=1, isa=ISA.ARM),
    memory=SingleChannelDDR3_1600("1GiB"),
    cache_hierarchy=cache,
)
core = board.get_processor().get_cores()[0].core
for k, v in {
    "fetchWidth": 4, "decodeWidth": 4, "renameWidth": 4,
    "dispatchWidth": 4, "issueWidth": 4, "wbWidth": 4, "commitWidth": 4,
    "numROBEntries": 128, "numPhysIntRegs": 128,
    "numPhysFloatRegs": 192, "numPhysVecRegs": 48,
}.items():
    setattr(core, k, v)
board.set_se_binary_workload(BinaryResource(args.cmd))
if args.maxinsts:
    core.max_insts_any_thread = args.maxinsts

sim = Simulator(board=board)
if args.max_ticks:
    sim.run(max_ticks=args.max_ticks)
else:
    sim.run()
