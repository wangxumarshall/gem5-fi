# rob_m003_fs.py — ROB-M003 FullSystem config.
#
# Reuses configs/example/arm/baremetal.py's create() (VExpress_GEM5_V1 +
# ArmO3CPU) and mounts CHAOSROBFault (m003 SUPPRESS_TARGET_BRK) + a read-only
# CHAOSCommitTrace v2 onto the O3 CPU. The M003 workload (rob_brk_el1) runs at
# EL3 (the reset exception level) and its handler count / continuation marker
# are observed through the commit trace.
#
# USAGE:
#   gem5.opt --outdir=<dir> configs/example/arm/rob_m003_fs.py \
#       --kernel=<m003_fs> --cpu o3 --mem-size 512MB \
#       --target_pc 0x80000848 [--count_only] [--events_to_skip=K] \
#       [--ctrace] [--maxinsts=NNN]

import argparse
import sys

import m5
from m5.objects import *
from m5.util import addToPath

m5.util.addToPath("../..")

import devices
import workloads
from common import MemConfig, ObjectList

import baremetal


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--kernel", default=None, help="bare-metal binary")
    parser.add_argument("--workload", default="ArmBaremetal")
    parser.add_argument("--disk-image", default=None)
    parser.add_argument("--readfile", default="")
    parser.add_argument("--cpu", default="atomic",
                        choices=list(baremetal.cpu_types.keys()))
    parser.add_argument("--cpu-freq", default="4GHz")
    parser.add_argument("--num-cores", type=int, default=1)
    parser.add_argument("--machine-type", default="VExpress_GEM5_V1")
    parser.add_argument("--mem-type", default="DDR3_1600_8x8")
    parser.add_argument("--mem-channels", type=int, default=1)
    parser.add_argument("--mem-ranks", type=int, default=None)
    parser.add_argument("--mem-size", default="2GiB")
    parser.add_argument("--checkpoint", action="store_true")
    parser.add_argument("--restore", default=None)
    parser.add_argument("--tarmac-gen", action="store_true")
    parser.add_argument("--tarmac-dest", default="stdoutput")
    parser.add_argument("--with-pmu", action="store_true")
    parser.add_argument("--semi-enable", action="store_true")
    parser.add_argument("--semi-stdin", default="stdin")
    parser.add_argument("--semi-stdout", default="stdout")
    parser.add_argument("--semi-stderr", default="stderr")
    parser.add_argument("--semi-path", default="")
    parser.add_argument("--exit-on-uart-eot", action="store_true")
    parser.add_argument("--dtb-gen", action="store_true")
    # ---- M003 args ----
    parser.add_argument("--model", default="m003")
    parser.add_argument("--target_pc", type=lambda x: int(x, 0), default=0)
    parser.add_argument("--count_only", action="store_true")
    parser.add_argument("--events_to_skip", type=lambda x: int(x, 0), default=0)
    parser.add_argument("--ctrace", action="store_true")
    parser.add_argument("--maxinsts", type=int, default=0)
    args = parser.parse_args()

    root = Root(full_system=True)
    root.system = baremetal.create(args)
    system = root.system

    # Round-3: redirect the UART terminal dump to the simulator stdout so the
    # Guest's ASCII Oracle block (ROB_M003_RESULT ... ROB_M003_END) is captured
    # in the driver's sim_stdout.log alongside CHAOS_CLIP_* / ROB_EXIT_*.
    system.terminal.outfile = "stdoutput"

    # Mount CHAOSROBFault + ctrace on the (single) O3 CPU.
    cpu = system.cpu_cluster[0].cpus[0]
    if args.maxinsts:
        cpu.max_insts_any_thread = args.maxinsts
    system.chaos_robfault = CHAOSROBFault(
        cpu=cpu, model=args.model, countOnly=args.count_only,
        eventsToSkip=args.events_to_skip, targetPc=args.target_pc,
        writeLog=True, traceFile="rob_fault_events.csv")
    if args.ctrace:
        system.chaos_ctrace = CHAOSCommitTrace(
            cpu=cpu, traceFile="commit_trace.csv.gz", writeLog=True, v2=True)

    m5.instantiate()

    while True:
        event = m5.simulate()
        cause = event.getCause()
        code = event.getCode()
        print(f"ROB_EXIT_CAUSE={cause}")
        print(f"ROB_EXIT_CODE={code}")
        break


if __name__ == "__m5_main__":
    main()
