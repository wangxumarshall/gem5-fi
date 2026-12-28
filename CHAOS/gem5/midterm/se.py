"""Single-core ARM SE test platform for the midterm branch."""
import json
import sys
from pathlib import Path
import m5.objects as objects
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

spec = json.loads(Path(sys.argv[1]).read_text())
processor = SimpleProcessor(cpu_type=CPUTypes.O3, num_cores=1, isa=ISA.ARM)
cpu = processor.get_cores()[0].core
cpu.decoupledFrontEnd = False
cpu.branchPred = objects.BranchPredictor(
    instShiftAmt=2, conditionalBranchPred=objects.TournamentBP(), requiresBTBHit=False)
board = SimpleBoard(
    clk_freq="2GHz", processor=processor, memory=SingleChannelDDR3_1600("1GiB"),
    cache_hierarchy=PrivateL1PrivateL2CacheHierarchy(
        l1d_size="64KiB", l1i_size="64KiB", l2_size="512KiB"))
board.set_se_binary_workload(binary=FileResource(spec["workload"], override=True))
for name, params in spec["objects"].items():
    board.midterm_injector = getattr(objects, name)(cpu=cpu, **params)
sim = Simulator(board=board, full_system=False)
sim.run()
print("MIDTERM_EXIT", sim.get_last_exit_event_cause())
