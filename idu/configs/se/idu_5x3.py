# idu_5x3.py — IDU unit 5-model / 5-context / 3-timing directed fault-injection
# SE config (AArch64 O3, coupled frontend) for M001-M004.
#
# Directed single-shot injection via CHAOSIDUFI (ordinal-based). Setting
# mutationEnabled=false yields count-only (preflight golden). M005 is NOT run
# here (ARM FullSystem config idu_m005_fs.py instead).
#
# Usage:
#   gem5.opt --outdir=<dir> idu_5x3.py --cmd=<elf> --args=C01 \
#       --model=M001 --context=C01 --timing=T01 \
#       --target-ordinal=3 --target-pc=0xNN \
#       [--mutation] [--trace-file=/abs/path.jsonl]

import argparse
import m5
from m5.objects import CHAOSIDUFI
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
p.add_argument("--model", default="NONE", help="M001..M004 or NONE")
p.add_argument("--sample-run-id", default="", help="unique sample run id")
p.add_argument("--context", default="", help="C01..C05")
p.add_argument("--timing", default="", help="T01..T03 / CTRL / COUNT")
p.add_argument("--target-ordinal", type=lambda x: int(x, 0), default=0,
               help="1-based eligible ordinal to inject at; 0 = count-only")
p.add_argument("--target-pc", type=lambda x: int(x, 0), default=0,
               help="frozen static target instruction PC")
p.add_argument("--mutation", action="store_true",
               help="enable mutation (default = count-only)")
p.add_argument("--trace-file", default="", help="absolute JSONL trace path")
args = p.parse_args()

cache_hierarchy = PrivateL1PrivateL2CacheHierarchy(
    l1d_size="64KiB", l1i_size="64KiB", l2_size="512KiB",
)
memory = SingleChannelDDR3_1600("1GiB")
processor = SimpleProcessor(cpu_type=CPUTypes.O3, num_cores=1, isa=ISA.ARM)
core0 = processor.get_cores()[0]
cpu0 = core0.core

cpu0.decoupledFrontEnd = False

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

idu_fi = CHAOSIDUFI(
    cpu=cpu0,
    mutationEnabled=bool(args.mutation),
    model=args.model,
    sampleRunID=args.sample_run_id,
    contextID=args.context,
    timingID=args.timing,
    targetOrdinal=args.target_ordinal,
    targetPC=args.target_pc,
    traceFile=args.trace_file,
)
board.chaos_idu_fi = idu_fi

simulator = Simulator(board=board, full_system=False)
simulator.run()