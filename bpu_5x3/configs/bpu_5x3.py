# bpu_5x3.py — BPU unit 5-model / 5-context / 3-timing directed fault-injection
# SE config (AArch64 O3, coupled frontend).
#
# Frozen platform (Excel sec 四/16_Predictor_Gates):
#   - AArch64 O3 SE, single core/thread, coupled frontend (decoupledFrontEnd=false)
#   - requiresBTBHit=false
#   - M001-M004: TournamentBP + SimpleBTB + RAS + SimpleIndirectPredictor
#   - M005:      LocalBP(localCtrBits=2, instShiftAmt=2)
#   - instShiftAmt=2 (fixed-size ARM ISA; lower 2 bits always zero)
#
# Directed single-shot injection via CHAOSBPUFI (ordinal-based, NOT the legacy
# CHAOSBPU probability/window injector). mutation_enabled=false => count-only.
#
# Usage:
#   gem5.opt --outdir=<dir> bpu_5x3.py --cmd=<elf> --args=C01 \
#       --predictor=TournamentBP --model=M001 --context=C01 --timing=T01 \
#       --target-ordinal=3 --target-pc=0xNN --good-target=0xNN \
#       --alt-target=0xNN [--mutation] [--trace-file=/abs/path.jsonl] \
#       [--maxinsts=N]

import argparse
import m5
from m5.objects import (
    BranchPredictor, TournamentBP, LocalBP, SimpleBTB,
    ReturnAddrStack, SimpleIndirectPredictor, CHAOSBPUFI,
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

p = argparse.ArgumentParser()
p.add_argument("--cmd", required=True, help="AArch64 static ELF workload path")
p.add_argument("--args", default="", help="argv passed to the SE binary")
p.add_argument("--predictor", default="TournamentBP",
               choices=["TournamentBP", "LocalBP"])
p.add_argument("--model", default="NONE",
               help="M001..M005 or NONE (passive)")
p.add_argument("--sample-run-id", default="", help="unique sample run id")
p.add_argument("--context", default="", help="C01..C05")
p.add_argument("--timing", default="", help="T01..T03 / CTRL / COUNT")
p.add_argument("--target-ordinal", type=lambda x: int(x, 0), default=0,
               help="1-based eligible ordinal to inject at; 0 = count-only")
p.add_argument("--target-pc", type=lambda x: int(x, 0), default=0,
               help="frozen static target branch PC")
p.add_argument("--ret-pc", type=lambda x: int(x, 0), default=0,
               help="M004: paired RET instruction PC")
p.add_argument("--good-target", type=lambda x: int(x, 0), default=0)
p.add_argument("--alt-target", type=lambda x: int(x, 0), default=0)
p.add_argument("--actual-dir-taken", type=int, default=1,
               choices=[0, 1], help="M002 frozen actual direction")
p.add_argument("--outer-branch-pc", type=lambda x: int(x, 0), default=0,
               help="C05: outer conditional branch PC (speculation boundary)")
p.add_argument("--watch-addrs", default="",
               help="comma-separated hex trace watch-list addresses")
p.add_argument("--mutation", action="store_true",
               help="enable mutation (default = count-only)")
p.add_argument("--trace-file", default="", help="absolute JSONL trace path")
p.add_argument("--maxinsts", type=int, default=0)
args = p.parse_args()

def _parse_watch(args_watch):
    out = []
    for tok in args_watch.split(","):
        tok = tok.strip()
        if tok:
            out.append(int(tok, 0))
    return out

cache_hierarchy = PrivateL1PrivateL2CacheHierarchy(
    l1d_size="64KiB", l1i_size="64KiB", l2_size="512KiB",
)
memory = SingleChannelDDR3_1600("1GiB")
processor = SimpleProcessor(cpu_type=CPUTypes.O3, num_cores=1, isa=ISA.ARM)
core0 = processor.get_cores()[0]
cpu0 = core0.core  # underlying BaseCPU SimObject

# Frozen platform: coupled frontend, BTB hit not required for branch detect.
cpu0.decoupledFrontEnd = False

# Frozen predictor configuration.
if args.predictor == "LocalBP":
    cond = LocalBP(localCtrBits=2)
else:
    cond = TournamentBP()

cpu0.branchPred = BranchPredictor(
    instShiftAmt=2,
    conditionalBranchPred=cond,
    requiresBTBHit=False,
    # btb / ras / indirectBranchPred use defaults:
    #   SimpleBTB(4096, assoc 1), ReturnAddrStack(16), SimpleIndirectPredictor
)

board = SimpleBoard(
    clk_freq="2GHz",
    processor=processor,
    memory=memory,
    cache_hierarchy=cache_hierarchy,
)
board.set_se_binary_workload(
    binary=FileResource(args.cmd, override=True),
    arguments=args.args.split() if args.args else [],
)

# Directed BPU 5x3 injector (count-only unless --mutation).
bpu_fi = CHAOSBPUFI(
    cpu=cpu0,
    mutationEnabled=bool(args.mutation),
    model=args.model,
    sampleRunID=args.sample_run_id,
    contextID=args.context,
    timingID=args.timing,
    predictor=args.predictor,
    targetOrdinal=args.target_ordinal,
    targetBranchPC=args.target_pc,
    retBranchPC=args.ret_pc,
    goodTarget=args.good_target,
    altTarget=args.alt_target,
    actualDirTaken=bool(args.actual_dir_taken),
    traceFile=args.trace_file,
    outerBranchPC=args.outer_branch_pc,
    watchAddrs=_parse_watch(args.watch_addrs),
)
board.chaos_bpu_fi = bpu_fi

if args.maxinsts:
    cpu0.max_insts = args.maxinsts

simulator = Simulator(board=board, full_system=False)
simulator.run()