#!/usr/bin/env python3
"""Dual-core ARM O3 full-system Classic platform for CACHE-M005."""
import argparse
import pathlib

from m5.objects import VExpress_GEM5_V1, NULL
from gem5.components.boards.arm_board import ArmBoard
from gem5.components.cachehierarchies.classic.private_l1_private_l2_cache_hierarchy import (
    PrivateL1PrivateL2CacheHierarchy,
)
from gem5.components.memory import DualChannelDDR4_2400
from gem5.components.processors.cpu_types import CPUTypes
from gem5.components.processors.simple_processor import SimpleProcessor
from gem5.isas import ISA
from gem5.resources.resource import (BootloaderResource, DiskImageResource,
                                     KernelResource)
from gem5.simulate.exit_event import ExitEvent
from gem5.simulate.simulator import Simulator

ASSETS = "/home/sdc/gem5-fi-ding/gem5-fs"

p = argparse.ArgumentParser()
p.add_argument("--cpu", default="O3", choices=["O3", "Atomic", "TIMING"])
p.add_argument("--readfile", default=None)
p.add_argument("--restore-checkpoint", default=None)
p.add_argument("--mem-size", default="2GiB")
p.add_argument("--max-ticks", type=int, default=0)
# The M005 skip-invalidate fault is not compatible with the SnoopFilter's
# holder bookkeeping (a skipped invalidate makes the L1D respond as a holder
# the filter no longer tracks -> snoop_filter.cc panic).  --nsf selects the
# same private-L1/private-L2 Classic topology with filter-less crossbars.
# A checkpoint must be created and restored under the same setting.
p.add_argument("--nsf", action="store_true")
p.add_argument("--cores", type=int, default=2)
args = p.parse_args()


class PrivateL1PrivateL2NoSnoopFilter(PrivateL1PrivateL2CacheHierarchy):
    def incorporate_cache(self, board):
        super().incorporate_cache(board)
        self.membus.snoop_filter = NULL
        for b in getattr(self, "l2buses", []):
            b.snoop_filter = NULL
        print("[fs_m005] snoop filters disabled (nsf topology)", flush=True)


cpu_map = {"O3": CPUTypes.O3, "Atomic": CPUTypes.ATOMIC,
           "TIMING": CPUTypes.TIMING}
Hier = (PrivateL1PrivateL2NoSnoopFilter if args.nsf
        else PrivateL1PrivateL2CacheHierarchy)
cache_hierarchy = Hier(
    l1d_size="32KiB", l1i_size="32KiB", l2_size="256KiB")
memory = DualChannelDDR4_2400(size=args.mem_size)
processor = SimpleProcessor(cpu_type=cpu_map[args.cpu], num_cores=args.cores,
                            isa=ISA.ARM)
board = ArmBoard(clk_freq="2GHz", processor=processor, memory=memory,
                 cache_hierarchy=cache_hierarchy,
                 platform=VExpress_GEM5_V1())
board.set_kernel_disk_workload(
    kernel=KernelResource(local_path=ASSETS + "/vmlinux"),
    disk_image=DiskImageResource(local_path=ASSETS + "/ubuntu.img",
                                 root_partition="/dev/vda1"),
    bootloader=BootloaderResource(local_path=ASSETS + "/boot.arm64"),
    readfile=args.readfile,
    kernel_args=["root=/dev/vda1", "rw", "console=ttyAMA0",
                 "earlycon=pl011,0x1c090000"],
)

if args.restore_checkpoint:
    ck = pathlib.Path(args.restore_checkpoint)
    if not ck.exists():
        raise FileNotFoundError(str(ck))
    board._checkpoint = ck
    print("[fs_m005] restore", ck, "cpu", args.cpu, flush=True)


def _oops():
    print("[fs_m005] KERNEL OOPS", flush=True)
    return True


sim = Simulator(board=board, full_system=True,
                on_exit_event={ExitEvent.KERNEL_OOPS: _oops})
if args.max_ticks:
    print("[fs_m005] max_ticks", args.max_ticks, flush=True)
    sim.run(max_ticks=args.max_ticks)
else:
    sim.run()
