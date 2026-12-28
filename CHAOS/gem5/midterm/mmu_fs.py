"""Use gem5's stock ARM bare-metal platform for an isolated M08 check."""
import json
import sys
from pathlib import Path
import m5
from m5.objects import MMUPropagation

configs = Path(__file__).resolve().parents[1] / "configs"
sys.path[:0] = [str(configs / "example/arm"), str(configs)]
import baremetal

spec = json.loads(Path(sys.argv[1]).read_text())
mode = "inject" if spec["inject"] else "control" if spec["objects"] else "baseline"
image = spec["workload"]
create_board = baremetal.create


def create(args):
    system = create_board(args)
    if mode != "baseline":
        system.midterm_mmu = MMUPropagation(
            cpu=system.cpu_cluster[0].cpus[0], **spec["objects"]["MMUPropagation"])
    return system


def bounded_run(args):
    event = m5.simulate(100000000)
    print("MMU_PROBE", mode, event.getCause(), event.getCode())


baremetal.create = create
baremetal.run = bounded_run
sys.argv = [sys.argv[0], "--kernel", image, "--cpu", "o3", "--mem-size", "1GiB"]
baremetal.main()
